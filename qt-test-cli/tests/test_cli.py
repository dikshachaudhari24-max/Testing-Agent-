"""Tests for interactive input collection and executor handoff."""

from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from cli.engine import TestRunRequest
from cli.main import (
    EXIT_EXECUTION_FAILURE,
    EXIT_INVALID_INPUT,
    EXIT_SUCCESS,
    main,
    run_interactive,
)


class InteractiveCliTests(unittest.TestCase):
    def test_test_subcommand_starts_interactive_flow(self) -> None:
        with patch("cli.main.run_interactive", return_value=EXIT_SUCCESS) as run_mock:
            exit_code = main(["test"])

        self.assertEqual(exit_code, EXIT_SUCCESS)
        run_mock.assert_called_once_with()

    def test_retries_invalid_paths_and_accepts_any_csv_columns(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            csv_path = root / "requirements.csv"
            app_path = root / "MyApp.exe"
            csv_path.write_text(
                "Test_ID,Req_ID,Test_Title,Test_Steps,Expected\n",
                encoding="utf-8",
            )
            app_path.touch()
            wrong_extension_path = root / "wrong.txt"
            wrong_extension_path.touch()
            answers = iter(
                [
                    str(root / "missing.csv"),
                    str(csv_path),
                    str(wrong_extension_path),
                    str(app_path),
                    "Test all buttons",
                ]
            )
            output = StringIO()

            exit_code = run_interactive(lambda _prompt: next(answers), output)

        result = output.getvalue()
        self.assertEqual(exit_code, EXIT_SUCCESS)
        self.assertIn("File not found", result)
        self.assertIn(".exe extension", result)
        self.assertIn("Inputs collected successfully.", result)
        self.assertIn(f"Requirements CSV: {csv_path}", result)
        self.assertIn(f"Qt application EXE: {app_path}", result)
        self.assertIn("Testing prompt: Test all buttons", result)
        self.assertIn("Requirements extraction will be handled", result)

    def test_empty_prompt_is_optional(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            csv_path = root / "requirements.csv"
            app_path = root / "MyApp.exe"
            csv_path.touch()
            app_path.touch()
            answers = iter([str(csv_path), str(app_path), ""])
            output = StringIO()

            exit_code = run_interactive(lambda _prompt: next(answers), output)

        self.assertEqual(exit_code, EXIT_SUCCESS)
        self.assertIn("Testing prompt: (none)", output.getvalue())

    def test_executor_receives_only_paths_and_prompt(self) -> None:
        class RecordingExecutor:
            request: TestRunRequest | None = None

            def execute(self, request: TestRunRequest) -> None:
                self.request = request

        with TemporaryDirectory() as directory:
            root = Path(directory)
            csv_path = root / "requirements.csv"
            app_path = root / "MyApp.exe"
            csv_path.touch()
            app_path.touch()
            answers = iter([str(csv_path), str(app_path), "Verify output labels"])
            output = StringIO()
            executor = RecordingExecutor()

            exit_code = run_interactive(
                lambda _prompt: next(answers), output, executor=executor
            )

        self.assertEqual(exit_code, EXIT_SUCCESS)
        self.assertEqual(
            executor.request,
            TestRunRequest(csv_path.resolve(), app_path.resolve(), "Verify output labels"),
        )

    def test_cancelled_input_returns_invalid_input_code(self) -> None:
        output = StringIO()
        exit_code = run_interactive(lambda _prompt: (_ for _ in ()).throw(EOFError()), output)

        self.assertEqual(exit_code, EXIT_INVALID_INPUT)
        self.assertIn("Input cancelled", output.getvalue())

    def test_executor_failure_returns_execution_failure_code(self) -> None:
        class BrokenExecutor:
            def execute(self, request: TestRunRequest) -> None:
                del request
                raise RuntimeError("executor failed")

        with TemporaryDirectory() as directory:
            root = Path(directory)
            csv_path = root / "requirements.csv"
            app_path = root / "MyApp.exe"
            csv_path.touch()
            app_path.touch()
            answers = iter([str(csv_path), str(app_path), ""])
            output = StringIO()

            exit_code = run_interactive(
                lambda _prompt: next(answers), output, executor=BrokenExecutor()
            )

        self.assertEqual(exit_code, EXIT_EXECUTION_FAILURE)
        self.assertIn("Execution failed: executor failed", output.getvalue())


if __name__ == "__main__":
    unittest.main()
