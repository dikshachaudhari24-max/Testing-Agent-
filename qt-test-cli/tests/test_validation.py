"""Tests for path existence, file type, and extension validation."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from cli.validation import InputValidationError, validate_file_path


class ValidationTests(unittest.TestCase):
    def test_accepts_existing_file_with_expected_extension(self) -> None:
        with TemporaryDirectory() as directory:
            csv_path = Path(directory) / "requirements.csv"
            # The CLI validates only the path and does not inspect this file.
            csv_path.touch()

            result = validate_file_path(str(csv_path), "Requirements CSV", ".csv")

        self.assertEqual(result, csv_path.resolve())

    def test_rejects_missing_file(self) -> None:
        with TemporaryDirectory() as directory:
            missing_path = Path(directory) / "missing.exe"
            with self.assertRaisesRegex(InputValidationError, "File not found"):
                validate_file_path(str(missing_path), "Application", ".exe")

    def test_rejects_directory_path(self) -> None:
        with TemporaryDirectory() as directory:
            with self.assertRaisesRegex(InputValidationError, "not a file"):
                validate_file_path(directory, "Application", ".exe")

    def test_rejects_wrong_extension(self) -> None:
        with TemporaryDirectory() as directory:
            text_path = Path(directory) / "requirements.txt"
            text_path.touch()
            with self.assertRaisesRegex(InputValidationError, r"\.csv extension"):
                validate_file_path(str(text_path), "Requirements CSV", ".csv")


if __name__ == "__main__":
    unittest.main()
