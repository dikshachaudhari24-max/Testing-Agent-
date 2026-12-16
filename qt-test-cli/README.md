# Qt Test CLI

A small, standalone Python command-line starter for preparing tests of Qt
desktop applications. It collects terminal paths, validates a requirements
CSV and an application file, then prints a run summary.

## Setup

Use Python 3.10 or newer. From this project directory, install the package in
editable mode:

```powershell
python -m pip install -e .
```

## Run

```powershell
qt-test test
```

The command asks for the requirements CSV path, the Qt application EXE path,
and an optional testing prompt. Paths can be pasted directly into the terminal.
If a path or CSV is invalid, the CLI explains the problem and asks again.

The summary is printed after validation. This starter has no Qt UI automation
engine, so it reports that execution is unavailable and explicitly states that
no tests were executed. Application analysis and test execution are represented
by interfaces in `cli/engine.py` for a future implementation.

## Requirements CSV format

The CSV must be UTF-8 text and include headers named `id` and `requirement`,
in any order. Header whitespace and capitalization are ignored. Each usable
row needs a non-empty ID and requirement description. Completely blank rows are
ignored, and at least one usable row is required. For example:

```csv
id,requirement
REQ-001,Launch the application and show its main window
REQ-002,Click the Save button and verify the status label
```

An example file is included at `input/requirements.csv`.

## Exit codes

- `0` means input validation and summary completed. The current version also
  reports that execution is unavailable.
- `2` means inputs were invalid or interactive input was cancelled.
- `3` is reserved for execution failures when a real executor is added.

## Limitations

- No application is launched and no UI tests are run.
- The EXE path is checked for existence and that it is a file. The program
  does not inspect its binary format or verify that it is a Qt application.
- Testing prompts are collected and displayed, but are not interpreted.
- No GUI, web server, Qt Creator integration, or model training is included.

## Run the CLI tests

From this directory, run:

```powershell
python -m unittest discover -s tests -v
```
