"""Tests for interactive retries, summary output, and execution status."""

from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from cli.engine import TestRunRequest
from cli.main import (
    EXIT_EXECUTION_FAILURE,
    EXIT_INVALID_INPUT,
    EXIT_SUCCESS,
    run_interactive,
)


class InteractiveCliTests(unittest.TestCase):
    def test_retries_invalid_paths_and_reports_execution_unavailable(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            csv_path = root / "requirements.csv"
            app_path = root / "MyApp.exe"
            csv_path.write_text(
                "id,requirement\nREQ-1,Check the output label\n", encoding="utf-8"
            )
            app_path.write_bytes(b"example executable placeholder")
            answers = iter(
                [str(root / "missing.csv"), str(csv_path), str(root), str(app_path), "Check labels"]
            )
            output = StringIO()

            exit_code = run_interactive(lambda _prompt: next(answers), output)

        result = output.getvalue()
        self.assertEqual(exit_code, EXIT_SUCCESS)
        self.assertIn("File not found", result)
        self.assertIn("Path is not a file", result)
        self.assertIn("Requirements loaded: 1", result)
        self.assertIn("REQ-1: Check the output label", result)
        self.assertIn("Execution unavailable", result)
        self.assertIn("No tests were executed", result)

    def test_optional_prompt_can_be_empty(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            csv_path = root / "requirements.csv"
            app_path = root / "MyApp.exe"
            csv_path.write_text("id,requirement\nREQ-1,Launch app\n", encoding="utf-8")
            app_path.write_bytes(b"example")
            answers = iter([str(csv_path), str(app_path), ""])
            output = StringIO()

            exit_code = run_interactive(lambda _prompt: next(answers), output)

        self.assertEqual(exit_code, EXIT_SUCCESS)
        self.assertIn("Testing prompt: (none)", output.getvalue())

    def test_cancelled_input_returns_invalid_input_code(self) -> None:
        output = StringIO()
        exit_code = run_interactive(lambda _prompt: (_ for _ in ()).throw(EOFError()), output)

        self.assertEqual(exit_code, EXIT_INVALID_INPUT)
        self.assertIn("Input cancelled", output.getvalue())

    def test_executor_failure_returns_execution_failure_code(self) -> None:
        class BrokenExecutor:
            def execute(self, request: TestRunRequest) -> None:
                del request
                raise RuntimeError("UI automation process failed")

        with TemporaryDirectory() as directory:
            root = Path(directory)
            csv_path = root / "requirements.csv"
            app_path = root / "MyApp.exe"
            csv_path.write_text("id,requirement\nREQ-1,Launch app\n", encoding="utf-8")
            app_path.write_bytes(b"example")
            answers = iter([str(csv_path), str(app_path), ""])
            output = StringIO()

            exit_code = run_interactive(
                lambda _prompt: next(answers), output, executor=BrokenExecutor()
            )

        self.assertEqual(exit_code, EXIT_EXECUTION_FAILURE)
        self.assertIn("Execution failed: UI automation process failed", output.getvalue())


if __name__ == "__main__":
    unittest.main()
