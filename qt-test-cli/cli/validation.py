"""Path validation for user-provided CLI inputs."""

from __future__ import annotations

from pathlib import Path


class InputValidationError(ValueError):
    """Raised when an input path is empty or does not point to a file."""


def validate_file_path(raw_path: str, label: str) -> Path:
    """Remove surrounding quotes and return an absolute path to an existing file."""

    cleaned_path = raw_path.strip()
    if len(cleaned_path) >= 2 and cleaned_path[0] == cleaned_path[-1]:
        if cleaned_path[0] in {"'", '"'}:
            cleaned_path = cleaned_path[1:-1].strip()

    if not cleaned_path:
        raise InputValidationError(f"{label} path cannot be empty.")

    path = Path(cleaned_path).expanduser()
    if not path.is_file():
        raise InputValidationError(f"File does not exist or is not a file: {path}")
    return path.resolve()
