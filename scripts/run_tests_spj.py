#!/usr/bin/env python3
"""Backward-compatible entry point for the judge with optional Python SPJ."""

import os
import re
import subprocess
import sys
import tempfile

import run_tests as judge


class CheckerConfigError(ValueError):
    """Invalid Special Judge configuration in a problem directory."""


def _read_problem_meta(problem_dir):
    meta_path = os.path.join(problem_dir, "meta.yml")
    if not os.path.isfile(meta_path):
        return {}
    try:
        with open(meta_path, "r", encoding="utf-8") as stream:
            contents = stream.read()
    except OSError as exc:
        raise CheckerConfigError(f"cannot read meta.yml: {exc}") from exc
    try:
        import yaml
    except ImportError as exc:
        if re.search(r"(?m)^(?:checker|['\"]checker['\"])\s*:", contents):
            raise CheckerConfigError(
                "Special Judge requires PyYAML; install pyyaml") from exc
        return {}
    try:
        config = yaml.safe_load(contents) or {}
    except yaml.YAMLError as exc:
        raise CheckerConfigError(f"cannot read meta.yml: {exc}") from exc
    if not isinstance(config, dict):
        raise CheckerConfigError("meta.yml must contain a mapping")
    return config


def _resolve_checker_path(problem_dir, lang, config):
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
            raise CheckerConfigError(
                "checker path must stay inside the problem directory")
    except ValueError as exc:
        raise CheckerConfigError("invalid checker path") from exc
    if not os.path.isfile(path):
        raise CheckerConfigError(f"checker file not found: {checker}")
    return path


def load_checker_config(problem_dir, lang):
    """Return a validated checker path, or None for legacy output comparison."""
    config = _read_problem_meta(problem_dir)
    return _resolve_checker_path(problem_dir, lang, config)


def _positive_int(config, key, default):
    value = config.get(key, default)
    if isinstance(value, bool):
        raise CheckerConfigError(f"{key} must be a positive integer")
    try:
        number = int(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise CheckerConfigError(f"{key} must be a positive integer") from exc
    if number <= 0 or str(value).strip() not in (str(number), f"+{number}"):
        raise CheckerConfigError(f"{key} must be a positive integer")
    return number


def run_checker(checker_path, input_data, output_data, answer_data,
                timeout_ms=5000, memory_mb=256, use_network=False, lang="py"):
    """Return (AC, WA, or IE, feedback) after running a trusted checker."""
    with tempfile.TemporaryDirectory(prefix="qwoi_checker_") as workdir:
        paths = [os.path.join(workdir, name)
                 for name in ("input", "output", "answer")]
        for path, contents in zip(paths, (input_data, output_data, answer_data)):
            with open(path, "wb") as stream:
                stream.write(contents)

        command = [sys.executable, checker_path, *paths]
        if not use_network:
            if not judge._check_unshare():
                return "IE", "Special Judge could not enable network isolation"
            command = ["unshare", "-n", "-r", *command]
        env = judge._clean_env(workdir, lang=lang, ml_mb=memory_mb)
        preexec = None
        if os.name == "posix":
            preexec = lambda: judge.set_limits(
                timeout_ms, memory_mb, fsize_mb=1)

        try:
            with (tempfile.TemporaryFile() as stdout_file,
                  tempfile.TemporaryFile() as stderr_file):
                completed = subprocess.run(
                    command,
                    stdin=subprocess.DEVNULL,
                    stdout=stdout_file,
                    stderr=stderr_file,
                    timeout=timeout_ms / 1000.0,
                    cwd=workdir,
                    env=env,
                    preexec_fn=preexec,
                    check=False,
                )
                stdout_file.seek(0, os.SEEK_END)
                stdout_size = stdout_file.tell()
                stderr_file.seek(0, os.SEEK_END)
                stderr_size = stderr_file.tell()
                if stdout_size + stderr_size > 4096:
                    return "IE", "Special Judge feedback exceeded 4096 bytes"
                stdout_file.seek(0)
                stderr_file.seek(0)
                stdout = stdout_file.read(4096)
                stderr = stderr_file.read(4096)
        except subprocess.TimeoutExpired:
            return "IE", f"Special Judge exceeded {timeout_ms} ms"
        except (OSError, subprocess.SubprocessError) as exc:
            return "IE", f"could not run Special Judge: {exc}"

        feedback = (stderr or stdout).decode("utf-8", "replace").strip()[:2000]
        if completed.returncode == 0:
            return "AC", feedback
        if completed.returncode == 1:
            return "WA", feedback
        return "IE", feedback or (
            f"Special Judge exited with status {completed.returncode}")


def _make_output_validator(problem_dir, lang, use_network):
    config = _read_problem_meta(problem_dir)
    checker_path = _resolve_checker_path(problem_dir, lang, config)
    if checker_path is None:
        return None

    timeout_ms = _positive_int(
        config, "checker_tle_ms", max(1000, judge.DEFAULT_TLE_MS))
    memory_mb = _positive_int(config, "checker_ml_mb", 256)

    def validate(input_data, output_data, answer_data):
        return run_checker(
            checker_path,
            input_data,
            output_data,
            answer_data,
            timeout_ms=timeout_ms,
            memory_mb=memory_mb,
            use_network=use_network,
            lang=lang,
        )

    return validate


def main():
    judge.main(output_validator_factory=_make_output_validator)


if __name__ == "__main__":
    main()
