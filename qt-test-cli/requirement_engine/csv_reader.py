"""Strict reader for comma-separated UTF-8 requirements files."""

from __future__ import annotations

import csv
from pathlib import Path

from requirement_engine.errors import RequirementExtractionError
from requirement_engine.models import ExtractedRequirements, ExtractedRow


def read_csv(csv_path: Path) -> ExtractedRequirements:
    """Read a UTF-8 or UTF-8-BOM CSV without changing field text or order."""
    path = Path(csv_path)
    try:
        with path.open("r", encoding="utf-8-sig", newline="") as stream:
            reader = csv.reader(stream, delimiter=",", strict=True)
            try:
                headers = next(reader)
            except StopIteration:
                raise RequirementExtractionError(f"CSV file is empty: {path}") from None
            except csv.Error as error:
                raise RequirementExtractionError(
                    f"Invalid CSV quoting in {path} near line {reader.line_num}: {error}"
                ) from error

            if not headers:
                raise RequirementExtractionError(
                    f"CSV file has no header row: {path} (line {reader.line_num})."
                )

            rows: list[ExtractedRow] = []
            skipped = 0
            try:
                for record in reader:
                    source_line = reader.line_num
                    if record == []:
                        skipped += 1
                        continue
                    if len(record) != len(headers):
                        raise RequirementExtractionError(
                            f"CSV record ending on line {source_line} contains "
                            f"{len(record)} fields. Expected {len(headers)} fields."
                        )
                    rows.append(ExtractedRow(len(rows) + 1, source_line, record))
            except csv.Error as error:
                raise RequirementExtractionError(
                    f"Invalid CSV quoting in {path} near line {reader.line_num}: {error}"
                ) from error
    except FileNotFoundError as error:
        raise RequirementExtractionError(f"CSV file not found: {path}") from error
    except PermissionError as error:
        raise RequirementExtractionError(f"Permission denied reading CSV file: {path}") from error
    except UnicodeDecodeError as error:
        raise RequirementExtractionError(
            f"Unsupported encoding in {path} at byte {error.start}; use UTF-8 or UTF-8 with BOM."
        ) from error
    except IsADirectoryError as error:
        raise RequirementExtractionError(f"CSV path is not a file: {path}") from error

    return ExtractedRequirements(path.resolve(), headers, rows, skipped)
