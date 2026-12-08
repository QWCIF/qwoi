import json
import os
import tempfile
import unittest

from scripts import run_tests
from scripts.run_tests_spj import (
    CheckerConfigError,
    _make_output_validator,
    load_checker_config,
    run_checker,
)


class SpecialJudgeTests(unittest.TestCase):
    def test_checker_accepts_multiple_valid_outputs(self):
        with tempfile.TemporaryDirectory() as root:
            checker = os.path.join(root, "checker.py")
            with open(checker, "w", encoding="utf-8") as stream:
                stream.write("import sys\nprint('valid')\nraise SystemExit(0)\n")
            verdict, feedback = run_checker(
                checker, b"input", b"alternate output", b"reference",
                use_network=True)
            self.assertEqual(verdict, "AC")
            self.assertEqual(feedback, "valid")

    def test_checker_rejects_output(self):
        with tempfile.TemporaryDirectory() as root:
            checker = os.path.join(root, "checker.py")
            with open(checker, "w", encoding="utf-8") as stream:
                stream.write("raise SystemExit(1)\n")
            verdict, _ = run_checker(
                checker, b"", b"", b"", use_network=True)
            self.assertEqual(verdict, "WA")

    def test_checker_crash_is_internal_error(self):
        with tempfile.TemporaryDirectory() as root:
            checker = os.path.join(root, "checker.py")
            with open(checker, "w", encoding="utf-8") as stream:
                stream.write("raise SystemExit(2)\n")
            verdict, message = run_checker(
                checker, b"", b"", b"", use_network=True)
            self.assertEqual(verdict, "IE")
            self.assertIn("status 2", message)

    def test_checker_timeout_is_internal_error(self):
        with tempfile.TemporaryDirectory() as root:
            checker = os.path.join(root, "checker.py")
            with open(checker, "w", encoding="utf-8") as stream:
                stream.write("import time\ntime.sleep(1)\n")
            verdict, message = run_checker(
                checker, b"", b"", b"", timeout_ms=50, use_network=True)
            self.assertEqual(verdict, "IE")
            self.assertIn("exceeded 50 ms", message)

    def test_checker_feedback_is_capped(self):
        with tempfile.TemporaryDirectory() as root:
            checker = os.path.join(root, "checker.py")
            with open(checker, "w", encoding="utf-8") as stream:
                stream.write("print('x' * 5000)\nraise SystemExit(1)\n")
            verdict, message = run_checker(
                checker, b"", b"", b"", use_network=True)
            self.assertEqual(verdict, "IE")
            self.assertIn("feedback exceeded 4096 bytes", message)

    def test_checker_supports_sibling_import(self):
        with tempfile.TemporaryDirectory() as root:
            checker = os.path.join(root, "checker.py")
            helper = os.path.join(root, "helper.py")
            with open(helper, "w", encoding="utf-8") as stream:
                stream.write("VALID = True\n")
            with open(checker, "w", encoding="utf-8") as stream:
                stream.write(
                    "from helper import VALID\n"
                    "raise SystemExit(0 if VALID else 1)\n")
            verdict, _ = run_checker(
                checker, b"", b"", b"", use_network=True)
            self.assertEqual(verdict, "AC")

    def test_checker_path_cannot_escape_problem(self):
        with tempfile.TemporaryDirectory() as root:
            problem = os.path.join(root, "problem")
            os.mkdir(problem)
            with open(os.path.join(problem, "meta.yml"), "w", encoding="utf-8") as stream:
                stream.write("checker: ../outside.py\n")
            with self.assertRaises(CheckerConfigError):
                load_checker_config(problem, "cpp")

    def test_no_checker_is_legacy_mode(self):
        with tempfile.TemporaryDirectory() as problem:
            with open(os.path.join(problem, "meta.yml"), "w", encoding="utf-8") as stream:
                stream.write("points: 100\n")
            self.assertIsNone(load_checker_config(problem, "cpp"))

    def test_judge_uses_checker_for_alternate_valid_output(self):
        with tempfile.TemporaryDirectory() as root:
            problem = os.path.join(root, "TASK")
            tests = os.path.join(problem, "tests")
            os.makedirs(tests)
            with open(os.path.join(problem, "meta.yml"), "w", encoding="utf-8") as stream:
                stream.write("checker: checker.py\n")
            with open(os.path.join(problem, "checker.py"), "w", encoding="utf-8") as stream:
                stream.write(
                    "import pathlib, sys\n"
                    "assert pathlib.Path(sys.argv[2]).read_text() == 'valid\\n'\n"
                    "raise SystemExit(0)\n"
                )
            with open(os.path.join(tests, "1.in"), "w", encoding="utf-8") as stream:
                stream.write("")
            with open(os.path.join(tests, "1.ans"), "w", encoding="utf-8") as stream:
                stream.write("different\n")
            source = os.path.join(root, "main.py")
            with open(source, "w", encoding="utf-8") as stream:
                stream.write("print('valid')\n")

            result_path = os.path.join(root, "result.json")
            run_tests.judge(
                lang="py",
                task="TASK",
                player="alice",
                source_path=source,
                out_path=result_path,
                problems_dir=root,
                use_network=True,
                output_validator_factory=_make_output_validator,
            )
            with open(result_path, encoding="utf-8") as stream:
                result = json.load(stream)

            self.assertEqual(result["verdict"], "AC")
            self.assertEqual(result["tests"][0]["verdict"], "AC")


if __name__ == "__main__":
    unittest.main()
