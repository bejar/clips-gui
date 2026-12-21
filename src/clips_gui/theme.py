"""Light and dark color themes, persisted in the application settings."""

from __future__ import annotations

from PySide6.QtCore import QSettings
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

from .widgets.highlighter import is_dark_palette

THEME_KEY = "ui/theme"
LIGHT = "light"
DARK = "dark"


def get_theme(settings: QSettings) -> str:
    """The stored theme, or the one matching the current system palette."""
    stored = settings.value(THEME_KEY)
    if stored in (LIGHT, DARK):
        return str(stored)
    app = QApplication.instance()
    if app is not None and is_dark_palette(app.palette()):
        return DARK
    return LIGHT


def set_theme(settings: QSettings, theme: str) -> None:
    settings.setValue(THEME_KEY, theme)
    settings.sync()


def apply_theme(app: QApplication, theme: str) -> None:
    """Switch the whole application to ``theme``."""
    # Fusion honors explicit palettes fully; some platform styles do not.
    app.setStyle("Fusion")
    app.setPalette(build_palette(theme))


def build_palette(theme: str) -> QPalette:
    """An explicit light or dark palette."""
    dark = theme == DARK
    if dark:
        window, base, alternate = "#2b2b2b", "#1e1e1e", "#333333"
        text, button, tooltip = "#e6e6e6", "#3c3c3c", "#3c3c3c"
        highlight, disabled, link = "#2f6fba", "#7f7f7f", "#6ab0ff"
    else:
        window, base, alternate = "#f0f0f0", "#ffffff", "#f5f5f5"
        text, button, tooltip = "#1f1f1f", "#e4e4e4", "#ffffdc"
        highlight, disabled, link = "#2f6fba", "#9e9e9e", "#0b5cad"

    palette = QPalette()
    role = QPalette.ColorRole
    palette.setColor(role.Window, QColor(window))
    palette.setColor(role.WindowText, QColor(text))
    palette.setColor(role.Base, QColor(base))
    palette.setColor(role.AlternateBase, QColor(alternate))
    palette.setColor(role.ToolTipBase, QColor(tooltip))
    palette.setColor(role.ToolTipText, QColor(text))
    palette.setColor(role.Text, QColor(text))
    palette.setColor(role.PlaceholderText, QColor(disabled))
    palette.setColor(role.Button, QColor(button))
    palette.setColor(role.ButtonText, QColor(text))
    palette.setColor(role.BrightText, QColor("#ffffff"))
    palette.setColor(role.Highlight, QColor(highlight))
    palette.setColor(role.HighlightedText, QColor("#ffffff"))
    palette.setColor(role.Link, QColor(link))

    group = QPalette.ColorGroup
    for disabled_role in (role.WindowText, role.Text, role.ButtonText):
        palette.setColor(group.Disabled, disabled_role, QColor(disabled))
    palette.setColor(
        group.Disabled, role.Highlight, QColor("#505050" if dark else "#d0d0d0")
    )
    return palette
