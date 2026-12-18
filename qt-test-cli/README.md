# Qt Test CLI and Requirement Engine

The CLI collects a requirements CSV path, a Qt application file path, and an
optional testing prompt. It then extracts and displays every CSV record while
preserving the supplied text. It does not analyze or launch the Qt application.

## Files and responsibilities

- `cli/main.py` collects inputs, calls the engine, and displays extracted data.
- `cli/validation.py` removes surrounding quotes and validates existing file paths.
- `requirement_engine/engine.py` exposes `RequirementEngine.extract()`.
- `requirement_engine/csv_reader.py` parses comma-separated UTF-8 CSV data.
- `requirement_engine/models.py` defines the structured extraction result.
- `requirement_engine/errors.py` defines extraction errors shown by the CLI.
- Root `main.py` adds this project to Python's import path and starts the CLI.

## Input flow

The CLI asks for the requirements file, Qt application file, then an optional
testing prompt. It validates the two paths as existing files. The requirement
engine reads the CSV and the CLI prints all columns and values for every
extracted record. Duplicate column names are preserved in the ordered header
and value lists.

## CSV format and accuracy

The reader supports comma-separated CSV encoded as UTF-8 or UTF-8 with a BOM.
It uses Python's built-in `csv` module, supports quoted commas and multiline
quoted cells, preserves header and cell strings (including empty cells), and
tracks the ending source line for each record. Completely blank physical lines
are skipped and counted. A row with the wrong number of fields or malformed
quoting stops extraction with a contextual error. Other encodings and delimiter
guessing are not supported. The file must contain a non-empty header row; no
particular column names are required.

## Error handling

Missing files, permission failures, unsupported encodings, empty files, missing
headers, malformed quoting, and inconsistent field counts are reported as
requirement extraction errors. On extraction failure, the CLI exits with code
`3`. Invalid input paths are requested again; cancelling input exits with code
`2`.

## Start the CLI

From the project root:

```powershell
python main.py test
```

From `qt-test-cli`:

```powershell
python -m cli.main test
```

Optional editable install and console command:

```powershell
python -m pip install -e .
qt-test test
```

## Example output

```text
[CLI] Inputs collected

[REQUIREMENT ENGINE] Reading CSV

Columns detected: 2
Records extracted: 1

--- Extracted Record 1 ---

Test_ID : TC-001
Description : Click Button 1, then verify the result

[REQUIREMENT ENGINE] Extraction completed successfully
```

## Current limitations

Only comma-separated UTF-8 CSV is supported. Extraction does not perform
Qwen/Ollama integration, requirement interpretation, Qt application analysis,
test generation, or Qt execution. The application path and prompt are collected
for future components.
