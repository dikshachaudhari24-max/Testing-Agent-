"""Interactive command-line entry point for the Qt test starter."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import TextIO

from cli.engine import (
    ExecutionUnavailableError,
    TestExecutor,
    TestRunRequest,
    UnavailableTestExecutor,
)
from cli.validation import (
    InputValidationError,
    Requirement,
    load_requirements,
    validate_file_path,
)

EXIT_SUCCESS = 0
EXIT_INVALID_INPUT = 2
EXIT_EXECUTION_FAILURE = 3


def _ask_for_valid_file(
    prompt: str,
    label: str,
    input_fn: Callable[[str], str],
    output: TextIO,
    validator: Callable[[str, str], Path] = validate_file_path,
) -> Path:
    """Keep asking until the user supplies a file that passes validation."""

    while True:
        raw_path = input_fn(prompt)
        try:
            return validator(raw_path, label)
        except InputValidationError as error:
            print(f"Error: {error}", file=output)
            print("Please enter a valid file path.", file=output)


def _ask_for_requirements(
    input_fn: Callable[[str], str], output: TextIO
) -> tuple[Path, list[Requirement]]:
    """Ask for a CSV path and repeat if either the path or its contents fail."""

    while True:
        csv_path = _ask_for_valid_file(
            "Enter requirements CSV path: ", "Requirements CSV", input_fn, output
        )
        try:
            return csv_path, load_requirements(csv_path)
        except InputValidationError as error:
            print(f"Error: {error}", file=output)
            print("Please choose a valid requirements CSV file.", file=output)


def run_interactive(
    input_fn: Callable[[str], str] = input,
    output: TextIO = sys.stdout,
    executor: TestExecutor | None = None,
) -> int:
    """Collect inputs, display a summary, and report engine availability."""

    try:
        csv_path, requirements = _ask_for_requirements(input_fn, output)
        application_path = _ask_for_valid_file(
            "Enter Qt application EXE path: ",
            "Qt application EXE",
            input_fn,
            output,
        )
        prompt = input_fn("Enter testing prompt (optional): ").strip() or None
    except (EOFError, KeyboardInterrupt):
        print("Input cancelled.", file=output)
        return EXIT_INVALID_INPUT

    print("\nSelected inputs", file=output)
    print(f"Requirements CSV: {csv_path}", file=output)
    print(f"Qt application EXE: {application_path}", file=output)
    print(f"Testing prompt: {prompt if prompt else '(none)'}", file=output)
    print(f"Requirements loaded: {len(requirements)}", file=output)
    for requirement in requirements:
        print(f"  - {requirement.id}: {requirement.description}", file=output)

    request = TestRunRequest(csv_path, application_path, requirements, prompt)
    try:
        selected_executor = executor or UnavailableTestExecutor()
        selected_executor.execute(request)
    except ExecutionUnavailableError as error:
        print(f"\nExecution unavailable: {error}", file=output)
        print("Input validation completed successfully.", file=output)
        # Validating and summarizing inputs is a successful CLI run. The message
        # above makes clear that no application tests were performed.
        return EXIT_SUCCESS
    except Exception as error:  # Future executors can surface operational failures.
        print(f"\nExecution failed: {error}", file=output)
        return EXIT_EXECUTION_FAILURE

    return EXIT_SUCCESS


def main(argv: Sequence[str] | None = None) -> int:
    """Parse the command and run its interactive flow."""

    parser = argparse.ArgumentParser(prog="qt-test")
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("test", help="validate inputs and prepare a test run")
    parser.parse_args(argv)
    return run_interactive()


if __name__ == "__main__":
    raise SystemExit(main())
