"""Root launcher for the qt-test-cli package."""

from pathlib import Path
import sys

PROJECT_DIR = Path(__file__).resolve().parent / "qt-test-cli"
sys.path.insert(0, str(PROJECT_DIR))

from cli.main import main  # noqa: E402


if __name__ == "__main__":
    if len(sys.argv) == 1:
        sys.argv.append("test")
    raise SystemExit(main())
