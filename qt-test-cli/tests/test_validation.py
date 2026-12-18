"""Tests for path-only input validation."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from cli.validation import InputValidationError, validate_file_path


class ValidationTests(unittest.TestCase):
    def test_accepts_any_existing_file_and_returns_absolute_path(self) -> None:
        with TemporaryDirectory() as directory:
            application_path = Path(directory) / "QTAutoTest.pro"
            application_path.touch()

            result = validate_file_path(str(application_path), "Application")

        self.assertEqual(result, application_path.resolve())
        self.assertTrue(result.is_absolute())

    def test_removes_surrounding_double_quotes(self) -> None:
        with TemporaryDirectory() as directory:
            file_path = Path(directory) / "requirements.csv"
            file_path.touch()

            result = validate_file_path(f'"{file_path}"', "Requirements")

        self.assertEqual(result, file_path.resolve())

    def test_removes_surrounding_single_quotes(self) -> None:
        with TemporaryDirectory() as directory:
            file_path = Path(directory) / "requirements file.csv"
            file_path.touch()

            result = validate_file_path(f"'{file_path}'", "Requirements")

        self.assertEqual(result, file_path.resolve())

    def test_rejects_empty_input(self) -> None:
        with self.assertRaisesRegex(InputValidationError, "cannot be empty"):
            validate_file_path("  ", "Requirements")

    def test_rejects_missing_file(self) -> None:
        with TemporaryDirectory() as directory:
            missing_path = Path(directory) / "missing.file"
            with self.assertRaisesRegex(InputValidationError, "does not exist"):
                validate_file_path(str(missing_path), "Application")

    def test_rejects_directory_path(self) -> None:
        with TemporaryDirectory() as directory:
            with self.assertRaisesRegex(InputValidationError, "not a file"):
                validate_file_path(directory, "Application")


if __name__ == "__main__":
    unittest.main()
