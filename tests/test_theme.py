"""Tests for the light/dark theme support."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from clips_gui.engine import Engine
from clips_gui.main_window import MainWindow
from clips_gui.theme import (
    DARK,
    LIGHT,
    THEME_KEY,
    apply_theme,
    build_palette,
    get_theme,
    set_theme,
)
from clips_gui.widgets.highlighter import is_dark_palette

_app: QApplication | None = None


def setUpModule() -> None:
    global _app
    _app = QApplication.instance() or QApplication([])


class ThemeTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.settings = QSettings(
            str(Path(self._tmp.name) / "settings.ini"), QSettings.Format.IniFormat
        )
        self._palette = _app.palette()

    def tearDown(self) -> None:
        _app.setPalette(self._palette)
        self._tmp.cleanup()

    def test_setting_round_trip(self) -> None:
        set_theme(self.settings, DARK)
        self.assertEqual(get_theme(self.settings), DARK)
        self.assertEqual(self.settings.value(THEME_KEY), DARK)
        set_theme(self.settings, LIGHT)
        self.assertEqual(get_theme(self.settings), LIGHT)

    def test_palettes_classify_as_light_and_dark(self) -> None:
        self.assertFalse(is_dark_palette(build_palette(LIGHT)))
        self.assertTrue(is_dark_palette(build_palette(DARK)))

    def test_default_follows_system_palette(self) -> None:
        _app.setPalette(build_palette(DARK))
        self.assertEqual(get_theme(self.settings), DARK)
        _app.setPalette(build_palette(LIGHT))
        self.assertEqual(get_theme(self.settings), LIGHT)

    def test_apply_theme(self) -> None:
        apply_theme(_app, DARK)
        self.assertTrue(is_dark_palette(_app.palette()))
        apply_theme(_app, LIGHT)
        self.assertFalse(is_dark_palette(_app.palette()))

    def test_view_menu_switches_theme(self) -> None:
        engine = Engine()
        window = MainWindow(engine, settings=self.settings)
        window._tabs.add_document("(defrule r1 (a) =>)\n")
        editor = window._tabs.current_editor()
        try:
            actions = window._theme_group.actions()
            self.assertEqual([action.isChecked() for action in actions], [True, False])
            actions[1].trigger()
            self.assertEqual(get_theme(self.settings), DARK)
            self.assertTrue(is_dark_palette(_app.palette()))
            self.assertTrue(actions[1].isChecked())
            self.assertTrue(editor.highlighter.is_dark)
            self.assertTrue(window._console._dark)
            actions[0].trigger()
            self.assertEqual(get_theme(self.settings), LIGHT)
            self.assertFalse(is_dark_palette(_app.palette()))
            self.assertFalse(editor.highlighter.is_dark)
            self.assertFalse(window._console._dark)
        finally:
            engine.shutdown()
            window.deleteLater()


if __name__ == "__main__":
    unittest.main()
