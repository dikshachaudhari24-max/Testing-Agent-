"""Public facade for requirement extraction."""

from pathlib import Path

from requirement_engine.csv_reader import read_csv
from requirement_engine.errors import RequirementExtractionError
from requirement_engine.models import ExtractedRequirements


class RequirementEngine:
    def extract(self, csv_path: Path) -> ExtractedRequirements:
        try:
            return read_csv(csv_path)
        except RequirementExtractionError:
            raise
        except OSError as error:
            raise RequirementExtractionError(f"Could not read CSV file {csv_path}: {error}") from error
