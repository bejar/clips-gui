"""Language selection and Qt translator loading."""

from __future__ import annotations

import json
from importlib.resources import files

from PySide6.QtCore import QLibraryInfo, QLocale, QObject, QSettings, QTranslator
from PySide6.QtWidgets import QApplication

SETTINGS_KEY = "ui/language"
SYSTEM = "system"
ENGLISH = "en"
LANGUAGE_CODES = (SYSTEM, ENGLISH, "es", "ca")

# Translators must stay referenced for the lifetime of the application.
_TRANSLATORS: list[QTranslator] = []


def get_language(settings: QSettings) -> str:
    """The saved language setting (one of :data:`LANGUAGE_CODES`)."""
    value = settings.value(SETTINGS_KEY, SYSTEM)
    return value if value in LANGUAGE_CODES else SYSTEM


def set_language(settings: QSettings, language: str) -> None:
    settings.setValue(SETTINGS_KEY, language)
    settings.sync()


def resolve_language(language: str) -> str:
    """Map the setting to a two-letter code, following the OS locale if needed."""
    if language != SYSTEM:
        return language
    return QLocale.system().name().split("_")[0]


def tr_args(text: str, *args: object) -> str:
    """Fill Qt-style ``%1``..``%N`` placeholders left in a translated string."""
    for number, value in enumerate(args, start=1):
        text = text.replace(f"%{number}", str(value))
    return text


def trn(obj: QObject, one: str, many: str, count: int, *args: object) -> str:
    """Translate a singular/plural pair, filling ``%1`` with the count."""
    template = one if count == 1 else many
    return tr_args(obj.tr(template), count, *args)


class CatalogTranslator(QTranslator):
    """QTranslator backed by a JSON ``source text -> translation`` catalog."""

    def __init__(self, catalog: dict[str, str], parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._catalog = catalog

    def translate(  # noqa: N802 (Qt override)
        self,
        context: str,
        source_text: str,
        disambiguation: str | None = None,
        n: int = -1,
    ) -> str:
        return self._catalog.get(source_text, "")


def load_catalog(code: str) -> dict[str, str]:
    """Read the translation catalog for a two-letter language code."""
    path = files("clips_gui").joinpath("translations", f"clips_gui_{code}.json")
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        return {}
    if not isinstance(data, dict):
        return {}
    return {key: value for key, value in data.items() if isinstance(value, str)}


def install_translators(app: QApplication, language: str) -> list[QTranslator]:
    """Install Qt translators for a language setting.

    Loads the application catalog plus Qt's own ``qtbase`` catalog so that
    standard dialog buttons are translated too. Returns the installed
    translators (kept alive internally as well).
    """
    code = resolve_language(language)
    if code == ENGLISH:
        return []
    catalog = load_catalog(code)
    if not catalog:
        return []

    translators: list[QTranslator] = []

    app_translator = CatalogTranslator(catalog, app)
    app.installTranslator(app_translator)
    translators.append(app_translator)

    qt_translator = QTranslator(app)
    qt_dir = QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)
    if qt_translator.load(f"qtbase_{code}", qt_dir) or qt_translator.load(
        f"qtbase_{code}", str(files("clips_gui").joinpath("translations"))
    ):
        app.installTranslator(qt_translator)
        translators.append(qt_translator)

    _TRANSLATORS.extend(translators)
    return translators
