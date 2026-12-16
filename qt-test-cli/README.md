# Qt Test CLI

A small, standalone Python command-line application that collects a requirements
CSV path, a Qt application EXE path, and an optional testing prompt.

## Setup

Use Python 3.10 or newer. From this project directory, install the package in
editable mode if you want the `qt-test` console command:

```powershell
python -m pip install -e .
```

## Run

From this project directory, start the interactive flow with:

```powershell
python -m cli.main test
```

The CLI asks for the requirements CSV path, the Qt application EXE path, and an
optional testing prompt. It checks that each path points to an existing file
with the expected `.csv` or `.exe` extension. Invalid paths are reported and
requested again.

The CLI does not open or inspect the CSV file. Any CSV column names and contents
are accepted. It does not launch the Qt application or run tests. It collects
the paths and prompt into a `TestRunRequest` and provides a `TestExecutor`
interface for future integration. Until an executor is supplied, it reports
that requirement extraction will be handled by the future Requirement Engine.

## Example interaction

```text
Enter requirements CSV path: C:\Users\Diksha\Downloads\requirements_detailed.csv
Enter Qt application EXE path: D:\MyApp\MyApp.exe
Enter testing prompt (optional): Test all buttons

Inputs collected successfully.
Requirements CSV: C:\Users\Diksha\Downloads\requirements_detailed.csv
Qt application EXE: D:\MyApp\MyApp.exe
Testing prompt: Test all buttons
Requirements extraction will be handled by the future Requirement Engine.
```

## Exit codes

- `0` means inputs were collected successfully.
- `2` means a path was invalid or interactive input was cancelled.
- `3` means a configured future executor reported an execution failure.

## Run the CLI tests

```powershell
python -m unittest discover -s tests -v
```
