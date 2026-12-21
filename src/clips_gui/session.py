"""Persist the open-tab session between launches."""

from __future__ import annotations

import json
from dataclasses import dataclass

from PySide6.QtCore import QSettings

_TABS_KEY = "session/tabs"
_CURRENT_KEY = "session/current-path"  # legacy, path-only payloads


@dataclass(frozen=True)
class SessionTab:
    """One tab to restore: its file, buffer text and cursor position."""

    path: str | None
    text: str = ""
    modified: bool = False
    cursor: int = 0


def save_session(
    settings: QSettings, tabs: list[SessionTab], current_index: int
) -> None:
    """Store every open tab (in order) and the active tab index."""
    payload = {
        "version": 2,
        "current": current_index,
        "tabs": [
            {
                "path": tab.path,
                "text": tab.text,
                "modified": tab.modified,
                "cursor": tab.cursor,
            }
            for tab in tabs
        ],
    }
    settings.setValue(_TABS_KEY, json.dumps(payload))
    settings.sync()


def load_session(settings: QSettings) -> tuple[list[SessionTab], int]:
    """Return ``(tabs, current_index)`` from the previous session.

    Malformed or missing data yields an empty session (``-1`` as index).
    Path-only payloads from older versions are still understood.
    """
    raw = settings.value(_TABS_KEY)
    if not raw:
        return [], -1
    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        return [], -1
    if isinstance(data, list):
        return _load_legacy(settings, data)
    if not isinstance(data, dict) or not isinstance(data.get("tabs"), list):
        return [], -1
    tabs: list[SessionTab] = []
    for entry in data["tabs"]:
        if not isinstance(entry, dict):
            continue
        path = entry.get("path")
        if not isinstance(path, str):
            path = None
        text = entry.get("text")
        if not isinstance(text, str):
            text = ""
        try:
            cursor = max(0, int(entry.get("cursor", 0)))
        except (TypeError, ValueError):
            cursor = 0
        tabs.append(
            SessionTab(
                path=path,
                text=text,
                modified=bool(entry.get("modified", False)),
                cursor=cursor,
            )
        )
    current = data.get("current", -1)
    if not isinstance(current, int) or not 0 <= current < len(tabs):
        current = -1
    return tabs, current


def _load_legacy(settings: QSettings, data: list) -> tuple[list[SessionTab], int]:
    paths = [entry for entry in data if isinstance(entry, str)]
    current_path = settings.value(_CURRENT_KEY) or None
    current = paths.index(current_path) if current_path in paths else -1
    return [SessionTab(path=path) for path in paths], current
