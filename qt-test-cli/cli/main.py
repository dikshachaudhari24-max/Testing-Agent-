"""Interactive command-line entry point for the Qt test starter."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import TextIO

from cli.engine import TestExecutor, TestRunRequest
from cli.validation import (
    InputValidationError,
    validate_file_path,
)

EXIT_SUCCESS = 0
EXIT_INVALID_INPUT = 2
EXIT_EXECUTION_FAILURE = 3


def _ask_for_valid_file(
    prompt: str,
    label: str,
    expected_extension: str,
    input_fn: Callable[[str], str],
    output: TextIO,
    validator: Callable[[str, str, str], Path] = validate_file_path,
) -> Path:
    """Keep asking until the user supplies a file that passes validation."""

    while True:
        raw_path = input_fn(prompt)
        try:
            return validator(raw_path, label, expected_extension)
        except InputValidationError as error:
            print(f"Error: {error}", file=output)
            print("Please enter a valid file path.", file=output)


def run_interactive(
    input_fn: Callable[[str], str] = input,
    output: TextIO = sys.stdout,
    executor: TestExecutor | None = None,
) -> int:
    """Collect paths and a prompt, then pass them to an optional executor."""

    try:
        csv_path = _ask_for_valid_file(
            "Enter requirements CSV path: ",
            "Requirements CSV",
            ".csv",
            input_fn,
            output,
        )
        application_path = _ask_for_valid_file(
            "Enter Qt application EXE path: ",
            "Qt application EXE",
            ".exe",
            input_fn,
            output,
        )
        prompt = input_fn("Enter testing prompt (optional): ").strip() or None
    except (EOFError, KeyboardInterrupt):
        print("Input cancelled.", file=output)
        return EXIT_INVALID_INPUT

    print("\nInputs collected successfully.", file=output)
    print(f"Requirements CSV: {csv_path}", file=output)
    print(f"Qt application EXE: {application_path}", file=output)
    print(f"Testing prompt: {prompt if prompt else '(none)'}", file=output)

    request = TestRunRequest(csv_path, application_path, prompt)
    if executor is None:
        print(
            "Requirements extraction will be handled by the future Requirement Engine.",
            file=output,
        )
        return EXIT_SUCCESS

    try:
        executor.execute(request)
    except Exception as error:  # Future executors can surface operational failures.
        print(f"\nExecution failed: {error}", file=output)
        return EXIT_EXECUTION_FAILURE

    return EXIT_SUCCESS


def main(argv: Sequence[str] | None = None) -> int:
    """Parse the command and run its interactive flow."""

    parser = argparse.ArgumentParser(prog="qt-test")
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("test", help="collect paths and an optional testing prompt")
    parser.parse_args(argv)
    return run_interactive()


if __name__ == "__main__":
    raise SystemExit(main())
