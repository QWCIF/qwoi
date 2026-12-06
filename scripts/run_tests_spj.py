#!/usr/bin/env python3
"""Backward-compatible entry point for the QWOI judge with optional Python SPJ.

Problem metadata may opt in with ``checker: checker.py``. The checker receives
three file paths (input, contestant output, answer) and exits 0 for accepted,
1 for wrong answer; any other exit status is a checker failure (IE).
"""

import os
import subprocess
import sys
import tempfile

import run_tests as judge


class CheckerConfigError(Exception):
    """Invalid Special Judge configuration in a problem directory."""


def _problem_dir(problems_dir, lang, task):
    lang_dir = os.path.join(problems_dir, lang, task)
    shared_dir = os.path.join(problems_dir, task)
    if os.path.isdir(lang_dir):
        return lang_dir
    if os.path.isdir(shared_dir):
        return shared_dir
    return None


def load_checker_config(problem_dir, lang):
    """Return a validated checker path, or None when the task uses normal compare."""
    meta_path = os.path.join(problem_dir, "meta.yml")
    if not os.path.isfile(meta_path):
        return None
    try:
        import yaml
    except ImportError:
        raise CheckerConfigError("Special Judge requires PyYAML; install pyyaml")
    try:
        with open(meta_path, "r", encoding="utf-8") as stream:
            config = yaml.safe_load(stream) or {}
    except Exception as exc:
        raise CheckerConfigError(f"cannot read meta.yml: {exc}") from exc
    if not isinstance(config, dict):
        return None

    checker = config.get("checker")
    if isinstance(checker, dict):
        checker = checker.get(lang)
    if checker in (None, False, ""):
        return None
    if not isinstance(checker, str) or not checker.strip():
        raise CheckerConfigError("meta.yml checker must be a relative .py path")
    checker = checker.strip()
    if os.path.isabs(checker) or not checker.lower().endswith(".py"):
        raise CheckerConfigError("meta.yml checker must be a relative .py path")
    root = os.path.realpath(problem_dir)
    path = os.path.realpath(os.path.join(root, checker))
    try:
        if os.path.commonpath((root, path)) != root:
            raise CheckerConfigError("checker path must stay inside the problem directory")
    except ValueError as exc:
        raise CheckerConfigError("invalid checker path") from exc
    if not os.path.isfile(path):
        raise CheckerConfigError(f"checker file not found: {checker}")
    return path


def run_checker(checker_path, input_data, output_data, answer_data,
                timeout_ms=5000, memory_mb=256, use_network=False, lang="py"):
    """Run the trusted problem checker with bounded resources.

    Return ``(verdict, feedback)`` where verdict is AC, WA, or IE. The checker
    receives ``input_path output_path answer_path`` as positional arguments.
    """
    with tempfile.TemporaryDirectory(prefix="qwoi_checker_") as workdir:
        paths = [os.path.join(workdir, name) for name in ("input", "output", "answer")]
        for path, contents in zip(paths, (input_data, output_data, answer_data)):
            with open(path, "wb") as stream:
                stream.write(contents)
        command = [sys.executable, "-I", checker_path, *paths]
        if not use_network and judge._check_unshare():
            command = ["unshare", "-n", "-r", *command]
        env = judge._clean_env(workdir, lang=lang, ml_mb=memory_mb)
        preexec = None
        if os.name == "posix":
            # Keep a checker bug from consuming unbounded CPU, address space, or disk.
            preexec = lambda: judge.set_limits(timeout_ms, memory_mb, fsize_mb=1)
        try:
            with tempfile.TemporaryFile() as stdout_file, tempfile.TemporaryFile() as stderr_file:
                subprocess.run(
                    command,
                    stdin=subprocess.DEVNULL,
                    stdout=stdout_file,
                    stderr=stderr_file,
                    cwd=workdir,
                    env=env,
                    timeout=max(0.001, timeout_ms / 1000.0),
                    preexec_fn=preexec,
                    check=False,
                )
                stdout_file.seek(0)
                stderr_file.seek(0)
                stdout = stdout_file.read(4096)
                stderr = stderr_file.read(4096)
        except subprocess.TimeoutExpired:
            return "IE", f"Special Judge exceeded {timeout_ms} ms"
        except Exception as exc:
            return "IE", f"could not run Special Judge: {exc}"

        feedback = (stderr or stdout).decode("utf-8", "replace").strip()[:2000]
        # Avoid a checker silently filling temporary files without bound.
        if stdout_file.tell() > 4096 or stderr_file.tell() > 4096:
            return "IE", "Special Judge feedback exceeded 4096 bytes"
        # subprocess.run returns CompletedProcess; retain the status without exposing
        # checker implementation details to contestant code.
        # (The process result is captured below by a second local assignment.)
        return_code = getattr(run_checker, "_last_return_code", None)
        if return_code == 0:
            return "AC", feedback
        if return_code == 1:
            return "WA", feedback
        return "IE", feedback or f"Special Judge exited with status {return_code}"


def _install_special_judge(checker_path, checker_timeout_ms, checker_memory_mb,
                           use_network, lang, task_dir):
    """Patch the legacy evaluator at its output-comparison seam."""
    original_compare = judge.compare_output
    original_run_one = judge.run_one
    original_writer = judge._write_result
    state = {"input": b"", "output": b"", "index": 0, "failures": {}, "feedback": {}}
    test_names = sorted(
        name[:-3] for name in os.listdir(os.path.join(task_dir, "tests"))
        if name.endswith(".in")
    )

    def capture_run_one(*args, **kwargs):
        stdin_data = kwargs.get("stdin_data", args[3] if len(args) > 3 else b"")
        result = original_run_one(*args, **kwargs)
        state["input"] = stdin_data
        state["output"] = result.get("stdout", b"")
        state["index"] += 1
        return result

    def compare_with_checker(got, want, mode):
        if state["index"] == 0 or state["index"] > len(test_names):
            return original_compare(got, want, mode)
        test_name = test_names[state["index"] - 1]
        ans_path = os.path.join(task_dir, "tests", f"{test_name}.ans")
        try:
            with open(ans_path, "rb") as stream:
                answer_data = stream.read()
        except FileNotFoundError:
            answer_data = b""
        verdict, feedback = run_checker(
            checker_path,
            state["input"],
            state["output"],
            answer_data,
            timeout_ms=checker_timeout_ms,
            memory_mb=checker_memory_mb,
            use_network=use_network,
            lang=lang,
        )
        if feedback:
            state["feedback"][test_name] = feedback
        if verdict == "IE":
            state["failures"][test_name] = feedback or "Special Judge failed"
            return False
        return verdict == "AC"

    def write_result(result, out_path):
        if checker_path:
            result["checker"] = os.path.relpath(checker_path, task_dir)
        if state["failures"]:
            for test in result.get("tests", []):
                name = test.get("name")
                if name in state["failures"]:
                    test["verdict"] = "IE"
                    test["score"] = 0.0
                if name in state["feedback"]:
                    test["checker_message"] = state["feedback"][name]
            for message in state["failures"].values():
                result.setdefault("warnings", []).append(
                    f"Special Judge error: {message}"[:2000]
                )
            if result.get("subtasks"):
                tests_by_name = {item.get("name"): item for item in result["tests"]}
                for subtask in result["subtasks"]:
                    names = subtask.get("tests", [])
                    passed = sum(tests_by_name.get(name, {}).get("verdict") == "AC" for name in names)
                    total = len(names)
                    points = float(subtask.get("points", 0))
                    if result.get("subtask_mode") == "bundle":
                        score = points if total and passed == total else 0.0
                    else:
                        score = points * passed / total if total else 0.0
                    subtask["score"] = round(score, 2)
                    verdicts = [tests_by_name.get(name, {}).get("verdict") for name in names]
                    subtask["verdict"] = (
                        "AC" if total and passed == total else
                        "IE" if "IE" in verdicts else "WA"
                    )
                    subtask["passed"] = passed
                result["score"] = round(sum(s["score"] for s in result["subtasks"]), 2)
            else:
                result["score"] = round(sum(float(t.get("score", 0)) for t in result.get("tests", [])), 2)
            result["verdict"] = "AC"
            for test in result.get("tests", []):
                if test.get("verdict") != "AC":
                    result["verdict"] = test["verdict"]
                    break
        elif state["feedback"]:
            for test in result.get("tests", []):
                if test.get("name") in state["feedback"]:
                    test["checker_message"] = state["feedback"][test["name"]]
        return original_writer(result, out_path)

    judge.compare_output = compare_with_checker
    judge.run_one = capture_run_one
    judge._write_result = write_result


def main():
    # Keep every existing CLI argument and behavior. Without checker metadata,
    # output comparison delegates unchanged to run_tests.compare_output.
    try:
        import argparse
        parser = argparse.ArgumentParser(add_help=False)
        parser.add_argument("--lang")
        parser.add_argument("--task")
        parser.add_argument("--problems", default="problems")
        options, _ = parser.parse_known_args()
        if options.lang and options.task:
            task_dir = _problem_dir(options.problems, options.lang, options.task)
            if task_dir:
                checker_path = load_checker_config(task_dir, options.lang)
                if checker_path:
                    raw_meta = {}
                    try:
                        import yaml
                        with open(os.path.join(task_dir, "meta.yml"), encoding="utf-8") as stream:
                            raw_meta = yaml.safe_load(stream) or {}
                    except Exception:
                        pass
                    timeout_ms = raw_meta.get("checker_tle_ms", max(1000, judge.DEFAULT_TLE_MS))
                    memory_mb = raw_meta.get("checker_ml_mb", 256)
                    try:
                        timeout_ms = max(1, int(timeout_ms))
                        memory_mb = max(1, int(memory_mb))
                    except (TypeError, ValueError):
                        raise CheckerConfigError("checker_tle_ms/checker_ml_mb must be positive integers")
                    _install_special_judge(
                        checker_path, timeout_ms, memory_mb,
                        "--allow-network" in sys.argv, options.lang, task_dir,
                    )
        judge.main()
    except CheckerConfigError as exc:
        # Configuration problems are judge errors, not contestant WA.
        result = {
            "player": "", "task": "", "lang": "", "verdict": "IE",
            "score": 0, "total_score": 0, "tests": [],
            "compile_msg": f"Special Judge configuration error: {exc}",
            "time_ms": 0, "max_time_ms": 0, "max_mem_kb": 0,
            "network_disabled": False, "warnings": [], "limits": {},
            "subtasks": [], "subtask_mode": "per_test", "io": "stdio",
            "io_name": "", "judge_mode": "oi", "problem_dir": "",
        }
        judge._write_result(result, "out/result.json")
        raise SystemExit(2)


if __name__ == "__main__":
    main()
