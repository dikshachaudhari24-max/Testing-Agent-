"""File path validation for CLI inputs."""

from __future__ import annotations

from pathlib import Path


class InputValidationError(ValueError):
    """Raised when a supplied path does not match the expected file type."""


def validate_file_path(raw_path: str, label: str, expected_extension: str) -> Path:
    """Return a normalized existing file path with the expected extension."""

    cleaned_path = raw_path.strip().strip('"')
    if not cleaned_path:
        raise InputValidationError(f"{label} path cannot be empty.")

    path = Path(cleaned_path).expanduser()
    if not path.exists():
        raise InputValidationError(f"File not found: {path}")
    if not path.is_file():
        raise InputValidationError(f"Path is not a file: {path}")
    if path.suffix.casefold() != expected_extension.casefold():
        raise InputValidationError(
            f"{label} file must have a {expected_extension} extension."
        )
    return path.resolve()
