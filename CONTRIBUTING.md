# Contributing

Thanks for your interest in CLIPS GUI!

## Development setup

```bash
git clone <repository-url>
cd CLIPS-gui
python -m pip install -e ".[dev]"
```

The `dev` extra installs `bumpver`, `build` and `twine`.

## Running the tests

```bash
python -m unittest discover -s tests -v
```

The GUI tests create Qt widgets; they force the `offscreen` platform
themselves, so they work on headless machines. If you run the app itself
without a display, use `QT_QPA_PLATFORM=offscreen`.

## Code guidelines

- Python 3.10+ is supported; keep syntax compatible with it.
- Match the existing style: type hints, `from __future__ import annotations`,
  private helpers prefixed with `_`.
- New user-facing strings must go through `tr()`/`trn()` and be added to both
  catalogs in `src/clips_gui/translations/`. The test suite fails if a string
  is missing a translation.
- Engine access from the GUI must go through `clips_gui.engine.Engine`.

## Versioning

The version is single-sourced in `src/clips_gui/__init__.py` and managed with
[bumpver](https://github.com/mbarkhau/bumpver):

```bash
bumpver update --patch   # or --minor / --major
```

## Pull requests

1. Fork the repository and create a topic branch.
2. Add tests for new behavior and make sure the full suite passes.
3. Update the README if the user-facing behavior changed.
4. Open the pull request; CI runs the test suite on Python 3.10-3.14.

## License

By contributing you agree that your contributions are licensed under the
project's MIT license (see [LICENSE](LICENSE)).
