"""Input validation for requirement CSV files and application executables."""

from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Requirement:
    """A single requirement loaded from the CSV input."""

    id: str
    description: str


class InputValidationError(ValueError):
    """Raised when a supplied path or file does not meet input requirements."""


def validate_file_path(raw_path: str, label: str) -> Path:
    """Return a normalized path after confirming it points to a file."""

    cleaned_path = raw_path.strip().strip('"')
    if not cleaned_path:
        raise InputValidationError(f"{label} path cannot be empty.")

    path = Path(cleaned_path).expanduser()
    if not path.exists():
        raise InputValidationError(f"File not found: {path}")
    if not path.is_file():
        raise InputValidationError(f"Path is not a file: {path}")
    return path.resolve()


def load_requirements(csv_path: Path) -> list[Requirement]:
    """Read requirements with required ``id`` and ``requirement`` columns."""

    try:
        with csv_path.open("r", encoding="utf-8-sig", newline="") as csv_file:
            reader = csv.DictReader(csv_file)
            if reader.fieldnames is None:
                raise InputValidationError("The requirements CSV is empty.")

            # Trim header whitespace and accept case-insensitive column names.
            field_lookup = {
                (name or "").strip().casefold(): name for name in reader.fieldnames
            }
            if "id" not in field_lookup or "requirement" not in field_lookup:
                raise InputValidationError(
                    "The CSV must include 'id' and 'requirement' columns."
                )

            requirements: list[Requirement] = []
            for row_number, row in enumerate(reader, start=2):
                requirement_id = (row.get(field_lookup["id"]) or "").strip()
                description = (row.get(field_lookup["requirement"]) or "").strip()
                if not requirement_id and not description:
                    continue
                if not requirement_id or not description:
                    raise InputValidationError(
                        f"CSV row {row_number} must have both an id and a requirement."
                    )
                requirements.append(Requirement(requirement_id, description))
    except UnicodeDecodeError as error:
        raise InputValidationError(
            "The requirements CSV must be readable as UTF-8 text."
        ) from error
    except csv.Error as error:
        raise InputValidationError(f"Could not parse the requirements CSV: {error}") from error
    except OSError as error:
        raise InputValidationError(f"Could not read the requirements CSV: {error}") from error

    if not requirements:
        raise InputValidationError("The CSV must contain at least one usable requirement row.")
    return requirements
