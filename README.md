# CLIPS GUI

A native desktop front end for the [CLIPS](https://www.clipsrules.net/) expert
system engine, written in Python with **PySide6** (Qt). The GUI drives the
native CLIPS interpreter installed on the machine as a subprocess.

## Requirements

- Python 3.10+
- PySide6 (installed with the package)
- The **CLIPS interpreter** (`clips`) installed on the system, e.g.:
  - Fedora: `sudo dnf install clips`
  - Debian/Ubuntu: `sudo apt install clips`

The interpreter is auto-detected (`CLIPS_BINARY` env var, then the saved
setting, then `clips` on `PATH`); it can be changed in **File > Settings...**.
Python dependencies are declared in `pyproject.toml`.

## Run from source

```bash
python run.py
```

or, without the convenience launcher:

```bash
PYTHONPATH=src python -m clips_gui
```

or install the package in editable mode:

```bash
python -m pip install -e .
clips-gui
```

## Current features

- Multi-tab CLIPS editor with syntax highlighting, line numbers and
  current-line highlight; `defrule`, `deffunction`, `defclass`, `definstances`
  and `defmodule` constructs get subtle background tints; keyword completion
  while typing (Tab/Enter accepts, Esc dismisses, closes an open parenthesis
  and skips over the existing `)`; toggle under View > Autocomplete); jumps to
  the offending line when loading fails
- Parenthesis matching: the pair next to the cursor is highlighted, with
  unmatched parentheses shown in an error color (strings/comments ignored)
- Find and replace in the editor (Edit > Find... / Replace..., Ctrl+F / Ctrl+H)
  with match-case, find next/previous and replace all
- New / Open (multiple files at once) / Save / Save As / Close Tab for `.clp`
  files; reopening a file focuses its existing tab
- Session restore: the tabs from the previous session reopen on launch with
  their contents (untitled and unsaved buffers included), along with the window
  position/size and the last directory used by file dialogs
- Load the current tab's buffer or a file from disk into the CLIPS interpreter;
  loads add to the current session (constructs and facts are kept, so a program
  can span several files) - use Clear Engine to start fresh; batch files run in
  the current session too (CLIPS > Batch Load File...)
- Run the agenda on a worker thread (GUI stays responsive) with Pause/Resume
  and single-step execution
- Source-level stepper: Step, breakpoint stops and Pause highlight the active
  `defrule` construct in the current tab
- Fact browser (grouped by template, with retract) and agenda viewer, both
  refreshed automatically after runs
- Integrated CLIPS-style console: inline `CLIPS>` prompt with command history,
  engine output interleaved like the CLI interpreter; a `(readline)` / `(read)`
  call in a command, batch file or rule switches the prompt to `>` so the
  next line typed is fed to the interpreter; the transcript can be saved to a
  text file (Edit > Save Output...) and the font size is adjustable from its
  context menu (Ctrl+wheel)
- Debug helpers: watch rules/facts/activations, rule breakpoints, matches
- English, Spanish and Catalan interface (View > Language; applies on restart)
- Light and dark themes (View > Theme), switched live and remembered between sessions
- Reset, Clear Engine, or Clear Working Memory (facts + instances, keeping rules)
- Output console captures CLIPS stdout/stderr, including load errors

## Tests

```bash
PYTHONPATH=src python -m unittest discover -s tests -v
```

## Languages

The interface is available in English, Spanish and Catalan. Choose the language
under **View > Language**; the change applies after a restart (the setting is
stored in `QSettings`). The default follows the system locale.

Translation catalogs live in `src/clips_gui/translations/clips_gui_<code>.json`
as a flat map of English source text to translated text. Qt's own `qtbase`
catalog is loaded alongside so standard dialog buttons are translated too.
Messages printed by the CLIPS interpreter itself remain in English.

## Desktop app (Linux)

Build a self-contained bundle and install it for the current user:

```bash
scripts/build.sh
scripts/install_desktop.sh
```

`build.sh` runs PyInstaller with `packaging/clips-gui.spec`; `install_desktop.sh`
copies the bundle to `~/.local/share/clips-gui/`, symlinks the launcher into
`~/.local/bin/` and registers "CLIPS GUI" in the application menu. The bundle in
`dist/clips-gui/` is self-contained except for the CLIPS interpreter itself,
which must be installed on the machine.

## Versioning

The version is single-sourced from `clips_gui.__version__` (in
`src/clips_gui/__init__.py`) and read by setuptools at build time. It is managed
with [bumpver](https://github.com/mbarkhau/bumpver):

```bash
python -m pip install -e ".[dev]"
bumpver update --patch   # or --minor / --major
```

`bumpver` rewrites the version in `__init__.py`; commit/tag/push are disabled in
`[tool.bumpver]` (enable them once the project lives in a git repository).

## Publishing to PyPI

Build the sdist and wheel, then check them:

```bash
python -m build
python -m twine check dist/clips_gui-*
```

Upload to Test PyPI first, then the real index:

```bash
python -m twine upload --repository testpypi dist/clips_gui-*
python -m twine upload dist/clips_gui-*
```

Credentials come from `~/.pypirc` or `TWINE_USERNAME` / `TWINE_PASSWORD`.

## Layout

```
src/clips_gui/
├── app.py                # QApplication setup and entry point
├── clips_process.py      # native CLIPS interpreter subprocess (pty)
├── engine.py             # facade over the interpreter + output parsers
├── main_window.py        # main window: menus, docks, toolbar
├── document.py           # EditorDocument: editor tab + file path
├── session.py            # QSettings-backed session save/load
└── widgets/
    ├── editor.py         # code editor with line numbers
    ├── editor_tabs.py    # tabbed document container
    ├── highlighter.py    # CLIPS syntax highlighting
    ├── cli_console.py    # integrated CLI console (output + inline prompt)
    ├── facts_view.py     # fact browser
    ├── agenda_view.py    # agenda viewer
    └── settings_dialog.py  # pick the CLIPS interpreter
```

## Contributing

Contributions are welcome - see [CONTRIBUTING.md](CONTRIBUTING.md). CI runs the
test suite on every push and pull request (`.github/workflows/ci.yml`), and
published GitHub releases are uploaded to PyPI through trusted publishing
(`.github/workflows/publish.yml`).

## License

MIT - see [LICENSE](LICENSE).
