"""Tests for file path and CSV requirement validation."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from cli.validation import InputValidationError, load_requirements, validate_file_path


class ValidationTests(unittest.TestCase):
    def test_loads_required_columns_and_ignores_blank_rows(self) -> None:
        with TemporaryDirectory() as directory:
            csv_path = Path(directory) / "requirements.csv"
            csv_path.write_text(
                " ID , Requirement \nR-1,Open the settings dialog\n,\n",
                encoding="utf-8",
            )

            requirements = load_requirements(csv_path)

        self.assertEqual(len(requirements), 1)
        self.assertEqual(requirements[0].id, "R-1")
        self.assertEqual(requirements[0].description, "Open the settings dialog")

    def test_rejects_missing_required_columns(self) -> None:
        with TemporaryDirectory() as directory:
            csv_path = Path(directory) / "requirements.csv"
            csv_path.write_text("name,description\nR-1,Do something\n", encoding="utf-8")

            with self.assertRaisesRegex(InputValidationError, "id.*requirement"):
                load_requirements(csv_path)

    def test_rejects_rows_missing_one_required_value(self) -> None:
        with TemporaryDirectory() as directory:
            csv_path = Path(directory) / "requirements.csv"
            csv_path.write_text("id,requirement\nR-1,\n", encoding="utf-8")

            with self.assertRaisesRegex(InputValidationError, "row 2"):
                load_requirements(csv_path)

    def test_rejects_empty_requirement_data(self) -> None:
        with TemporaryDirectory() as directory:
            csv_path = Path(directory) / "requirements.csv"
            csv_path.write_text("id,requirement\n,\n", encoding="utf-8")

            with self.assertRaisesRegex(InputValidationError, "at least one"):
                load_requirements(csv_path)

    def test_requires_an_existing_file(self) -> None:
        with self.assertRaisesRegex(InputValidationError, "File not found"):
            validate_file_path("missing.exe", "Application")

    def test_rejects_directory_path(self) -> None:
        with TemporaryDirectory() as directory:
            with self.assertRaisesRegex(InputValidationError, "not a file"):
                validate_file_path(directory, "Application")


if __name__ == "__main__":
    unittest.main()
