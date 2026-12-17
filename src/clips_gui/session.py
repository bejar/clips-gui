"""Persist the open-tab session between launches."""

from __future__ import annotations

import json

from PySide6.QtCore import QSettings

_TABS_KEY = "session/tabs"
_CURRENT_KEY = "session/current-path"


def save_session(settings: QSettings, paths: list[str], current_path: str | None) -> None:
    """Store the open file paths (in tab order) and the active tab's path."""
    settings.setValue(_TABS_KEY, json.dumps(paths))
    settings.setValue(_CURRENT_KEY, current_path or "")
    settings.sync()


def load_session(settings: QSettings) -> tuple[list[str], str | None]:
    """Return ``(paths, current_path)`` from the previous session.

    Malformed or missing data yields an empty session.
    """
    raw = settings.value(_TABS_KEY)
    if not raw:
        return [], None
    try:
        paths = json.loads(raw)
    except (TypeError, ValueError):
        return [], None
    if not isinstance(paths, list):
        return [], None
    clean_paths = [entry for entry in paths if isinstance(entry, str)]

    current = settings.value(_CURRENT_KEY) or None
    if current is not None and not isinstance(current, str):
        current = None
    return clean_paths, current
