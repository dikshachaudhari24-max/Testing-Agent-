"""Interfaces for future application analysis and UI test execution."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from cli.validation import Requirement


@dataclass(frozen=True)
class TestRunRequest:
    """Validated inputs passed to an execution engine."""

    requirements_path: Path
    application_path: Path
    requirements: list[Requirement]
    prompt: str | None


class ApplicationAnalyzer(Protocol):
    """Interface for inspecting a Qt application before testing."""

    def analyze(self, application_path: Path) -> str:
        """Return a human-readable analysis summary."""


class TestExecutor(Protocol):
    """Interface for executing requirements against a Qt application."""

    def execute(self, request: TestRunRequest) -> None:
        """Run the requested UI tests or raise an execution error."""


class ExecutionUnavailableError(RuntimeError):
    """Raised when no real UI automation engine has been configured."""


class UnavailableTestExecutor:
    """Default executor that clearly reports the current implementation limit."""

    def execute(self, request: TestRunRequest) -> None:
        del request  # Inputs are intentionally not acted on by this placeholder.
        raise ExecutionUnavailableError(
            "No Qt UI automation engine is configured. No tests were executed."
        )
