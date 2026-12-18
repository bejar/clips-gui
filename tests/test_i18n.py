"""Tests for the translation catalogs and language setting."""

from __future__ import annotations

import ast
import os
import tempfile
import unittest
from importlib.resources import files
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QCoreApplication, QObject, QSettings
from PySide6.QtWidgets import QApplication

from clips_gui.i18n import (
    SYSTEM,
    CatalogTranslator,
    get_language,
    install_translators,
    load_catalog,
    resolve_language,
    set_language,
    trn,
)

_app: QApplication | None = None


def setUpModule() -> None:
    global _app
    _app = QApplication.instance() or QApplication([])


def source_strings() -> set[str]:
    """Every literal passed to tr()/trn() in the package sources."""
    strings: set[str] = set()
    for path in files("clips_gui").rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
            args = node.args
            if (
                name == "tr"
                and args
                and isinstance(args[0], ast.Constant)
                and isinstance(args[0].value, str)
            ):
                strings.add(args[0].value)
            elif (
                name == "trn"
                and len(args) >= 3
                and isinstance(args[1], ast.Constant)
                and isinstance(args[2], ast.Constant)
            ):
                strings.add(args[1].value)
                strings.add(args[2].value)
    return strings


class CatalogTest(unittest.TestCase):
    def test_source_strings_were_found(self) -> None:
        self.assertGreater(len(source_strings()), 50)

    def test_catalogs_are_complete(self) -> None:
        wanted = source_strings()
        for code in ("es", "ca"):
            with self.subTest(code=code):
                catalog = load_catalog(code)
                missing = sorted(wanted - set(catalog))
                self.assertEqual(missing, [], f"{code} catalog is missing entries")
                empty = [key for key, value in catalog.items() if not value.strip()]
                self.assertEqual(empty, [])

    def test_catalog_translator(self) -> None:
        translator = CatalogTranslator(load_catalog("es"))
        self.assertEqual(translator.translate("MainWindow", "&File"), "&Archivo")
        self.assertEqual(translator.translate("MainWindow", "unknown string"), "")

    def test_install_translators(self) -> None:
        app = QApplication.instance()
        translators = install_translators(app, "ca")
        try:
            self.assertTrue(translators)
            self.assertEqual(QCoreApplication.translate("MainWindow", "&File"), "&Fitxer")
        finally:
            for translator in translators:
                app.removeTranslator(translator)

    def test_english_needs_no_translator(self) -> None:
        app = QApplication.instance()
        self.assertEqual(install_translators(app, "en"), [])

    def test_trn(self) -> None:
        obj = QObject()
        self.assertEqual(trn(obj, "%1 cat", "%1 cats", 1), "1 cat")
        self.assertEqual(trn(obj, "%1 cat", "%1 cats", 3), "3 cats")


class LanguageSettingTest(unittest.TestCase):
    def test_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            settings = QSettings(
                str(Path(tmp) / "settings.ini"), QSettings.Format.IniFormat
            )
            self.assertEqual(get_language(settings), SYSTEM)
            set_language(settings, "es")
            self.assertEqual(get_language(settings), "es")
            settings.setValue("ui/language", "bogus")
            self.assertEqual(get_language(settings), SYSTEM)

    def test_resolve_language(self) -> None:
        self.assertEqual(resolve_language("es"), "es")
        self.assertEqual(resolve_language("en"), "en")
        for locale, expected in (("es_ES", "es"), ("ca_ES", "ca"), ("C", "C")):
            with self.subTest(locale=locale), patch("clips_gui.i18n.QLocale") as qlocale:
                qlocale.system.return_value.name.return_value = locale
                self.assertEqual(resolve_language(SYSTEM), expected)

    def test_system_c_locale_needs_no_translator(self) -> None:
        with patch("clips_gui.i18n.QLocale") as qlocale:
            qlocale.system.return_value.name.return_value = "C"
            self.assertEqual(install_translators(QApplication.instance(), SYSTEM), [])


if __name__ == "__main__":
    unittest.main()
