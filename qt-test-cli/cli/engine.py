"""Request and interface for a future Qt application test executor."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol


@dataclass(frozen=True)
class TestRunRequest:
    """User-provided paths and prompt passed to a future test executor."""

    requirements_path: Path
    application_path: Path
    prompt: str | None


class TestExecutor(Protocol):
    """Interface for a future component that handles the collected inputs."""

    def execute(self, request: TestRunRequest) -> None:
        """Accept a request for later application analysis and testing."""
