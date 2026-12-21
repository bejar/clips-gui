"""Application setup and entry point."""

from __future__ import annotations

import sys
from importlib.resources import files

from PySide6.QtCore import QSettings
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from .clips_process import find_clips_binary
from .engine import Engine
from .i18n import get_language, install_translators
from .main_window import MainWindow
from .theme import apply_theme, get_theme


def app_icon() -> QIcon:
    """The application icon, from package data (works in frozen builds too)."""
    return QIcon(str(files("clips_gui").joinpath("resources", "clips-gui.svg")))


def main(argv: list[str] | None = None) -> int:
    """Create the application, show the main window and enter the event loop."""
    app = QApplication(sys.argv if argv is None else argv)
    app.setApplicationName("CLIPS GUI")
    app.setApplicationDisplayName("CLIPS GUI")
    app.setOrganizationName("CLIPS GUI")
    app.setWindowIcon(app_icon())

    settings = QSettings()
    apply_theme(app, get_theme(settings))
    install_translators(app, get_language(settings))

    engine = Engine(binary=find_clips_binary(settings))
    window = MainWindow(engine, settings=settings)
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
