import os
import tempfile
import unittest

from scripts.run_tests_spj import load_checker_config, run_checker, CheckerConfigError


class SpecialJudgeTests(unittest.TestCase):
    def test_checker_accepts_multiple_valid_outputs(self):
        with tempfile.TemporaryDirectory() as root:
            checker = os.path.join(root, "checker.py")
            with open(checker, "w", encoding="utf-8") as stream:
                stream.write("import sys\nprint('valid')\nraise SystemExit(0)\n")
            verdict, feedback = run_checker(checker, b"input", b"alternate output", b"reference")
            self.assertEqual(verdict, "AC")
            self.assertEqual(feedback, "valid")

    def test_checker_rejects_output(self):
        with tempfile.TemporaryDirectory() as root:
            checker = os.path.join(root, "checker.py")
            with open(checker, "w", encoding="utf-8") as stream:
                stream.write("raise SystemExit(1)\n")
            verdict, _ = run_checker(checker, b"", b"", b"")
            self.assertEqual(verdict, "WA")

    def test_checker_crash_is_internal_error(self):
        with tempfile.TemporaryDirectory() as root:
            checker = os.path.join(root, "checker.py")
            with open(checker, "w", encoding="utf-8") as stream:
                stream.write("raise SystemExit(2)\n")
            verdict, message = run_checker(checker, b"", b"", b"")
            self.assertEqual(verdict, "IE")
            self.assertIn("status 2", message)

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


if __name__ == "__main__":
    unittest.main()
