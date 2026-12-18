"""Interactive command-line entry point for the Qt test starter."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import TextIO

from requirement_engine.engine import RequirementEngine
from requirement_engine.errors import RequirementExtractionError
from cli.validation import (
    InputValidationError,
    validate_file_path,
)

EXIT_SUCCESS = 0
EXIT_INVALID_INPUT = 2
EXIT_EXTRACTION_FAILURE = 3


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


def run_interactive(
    input_fn: Callable[[str], str] = input,
    output: TextIO = sys.stdout,
    engine: RequirementEngine | None = None,
) -> int:
    """Collect and validate inputs, then extract and display CSV records."""

    try:
        csv_path = _ask_for_valid_file(
            "Enter requirements file path: ",
            "Requirements file",
            input_fn,
            output,
        )
        application_path = _ask_for_valid_file(
            "Enter Qt application file path: ",
            "Qt application file",
            input_fn,
            output,
        )
        prompt = input_fn("Enter testing prompt (optional): ").strip() or None
    except (EOFError, KeyboardInterrupt):
        print("Input cancelled.", file=output)
        return EXIT_INVALID_INPUT

    print("\n[CLI] Inputs collected", file=output)
    print(f"Requirements file: {csv_path}", file=output)
    print(f"Qt application file: {application_path}", file=output)
    print(f"Testing prompt: {prompt if prompt else '(none)'}", file=output)

    engine = engine or RequirementEngine()
    print("\n[REQUIREMENT ENGINE] Reading CSV", file=output)
    try:
        result = engine.extract(csv_path)
    except RequirementExtractionError as error:
        print("\n[REQUIREMENT ENGINE] Extraction failed", file=output)
        print(f"\nReason\n{error}", file=output)
        return EXIT_EXTRACTION_FAILURE

    print(f"\nColumns detected: {len(result.headers)}", file=output)
    print(f"Records extracted: {len(result.rows)}", file=output)
    if result.skipped_blank_records:
        print(f"Blank records skipped: {result.skipped_blank_records}", file=output)

    for row in result.rows:
        print(f"\n--- Extracted Record {row.record_number} ---\n", file=output)
        for header, value in zip(result.headers, row.values):
            print(f"{header:<{max((len(h) for h in result.headers), default=0)}} : {value}", file=output)

    print("\n[REQUIREMENT ENGINE] Extraction completed successfully", file=output)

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
