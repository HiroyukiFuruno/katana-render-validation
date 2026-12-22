from __future__ import annotations

import hashlib
from pathlib import Path
from subprocess import CalledProcessError
import tempfile
import unittest
from unittest.mock import patch
from typing import BinaryIO

from execution import run_commands


class Process:
    returncode = 0

    def wait(self) -> int:
        return self.returncode


class FailedProcess(Process):
    returncode = 7


class ExecutionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name).resolve()
        self.output = (self.root / "output").resolve()
        self.output.mkdir()

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_runs_through_rtk_and_returns_hashed_summary(self) -> None:
        def start(*_args: object, stdout: BinaryIO, stderr: BinaryIO, **_kwargs: object) -> Process:
            stdout.write(b"out")
            stderr.write(b"err")
            return Process()

        with patch("execution.subprocess.Popen", side_effect=start) as run:
            result = run_commands(self.root, self.output, [("check", ("python3", "-c", "print(1)"))], {"PATH": "/usr/bin"})
        self.assertEqual(run.call_args.args[0], ("rtk", "proxy", "python3", "-c", "print(1)"))
        self.assertEqual(result[0]["stdout"], hashlib.sha256(b"out").hexdigest())
        self.assertEqual(result[0]["stderr"], hashlib.sha256(b"err").hexdigest())
        self.assertGreater(result[0]["elapsed_ns"], 0)
        self.assertTrue((self.output / "000-check.argv").is_file())
        self.assertTrue((self.output / "000-check.stdout").is_file())
        self.assertTrue((self.output / "execution.json").is_file())

    def test_environment_update_is_scoped_to_subsequent_commands(self):
        env = {"PATH": "/usr/bin"}
        observed = []

        def change(name: str, child: dict[str, str]) -> None:
            observed.append(name)
            child["PATH"] = "/usr/bin:/bin"

        with patch("execution.subprocess.Popen", return_value=Process()) as launched:
            run_commands(self.root, self.output, [("a", ("true",)), ("b", ("true",))],
                         env, after_success=change)
        self.assertEqual([c.kwargs["env"]["PATH"] for c in launched.call_args_list],
                         ["/usr/bin", "/usr/bin:/bin"])
        self.assertEqual(observed, ["a", "b"])
        self.assertEqual(env, {"PATH": "/usr/bin"})

    def test_rejects_duplicate_label_and_escape_before_launch(self) -> None:
        with patch("execution.subprocess.Popen") as run:
            with self.assertRaises(ValueError):
                run_commands(self.root, self.output, [("same", ("echo", "x")), ("same", ("echo", "y"))], {})
            with self.assertRaises(ValueError):
                run_commands(self.root, self.output, [("escape", ("echo", "../outside"))], {})
        run.assert_not_called()

    def test_records_nonzero_exit_before_raising(self) -> None:
        def start(*_args: object, stdout: BinaryIO, stderr: BinaryIO, **_kwargs: object) -> FailedProcess:
            stdout.write(b"failed")
            stderr.write(b"diagnostic")
            return FailedProcess()

        with patch("execution.subprocess.Popen", side_effect=start), self.assertRaises(CalledProcessError):
            run_commands(self.root, self.output, [("failed", ("echo", "x"))], {})
        record = (self.output / "000-failed.json").read_text(encoding="utf-8")
        self.assertIn('"exit": 7', record)

    def test_rejects_empty_commands(self) -> None:
        with patch("execution.subprocess.Popen") as run, self.assertRaises(ValueError):
            run_commands(self.root, self.output, [], {})
        run.assert_not_called()

    def test_rejects_existing_output_before_launch(self) -> None:
        (self.output / "000-check.stdout").write_bytes(b"old")
        with patch("execution.subprocess.Popen") as run, self.assertRaises(FileExistsError):
            run_commands(self.root, self.output, [("check", ("echo", "x"))], {})
        run.assert_not_called()
