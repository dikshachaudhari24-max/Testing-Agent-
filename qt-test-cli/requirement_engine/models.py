"""Data models returned by requirement extraction."""

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class ExtractedRow:
    record_number: int
    source_line: int
    values: list[str]


@dataclass(frozen=True)
class ExtractedRequirements:
    source_path: Path
    headers: list[str]
    rows: list[ExtractedRow]
    skipped_blank_records: int
