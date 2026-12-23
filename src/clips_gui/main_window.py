"""Main application window: tabbed editor, console dock, menus and toolbar."""

from __future__ import annotations

import re
from pathlib import Path

from PySide6.QtCore import QSettings, Qt
from PySide6.QtGui import QAction, QActionGroup, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QDockWidget,
    QFileDialog,
    QInputDialog,
    QMainWindow,
    QMessageBox,
    QStyle,
    QToolBar,
    QVBoxLayout,
    QWidget,
)

from . import __version__
from .clips_process import find_clips_binary
from .document import EditorDocument
from .engine import Engine, EngineError, has_error_marker, quote_clips_string
from .i18n import get_language, set_language, tr_args, trn
from .session import SessionTab, load_session, save_session
from .theme import DARK, LIGHT, apply_theme, get_theme, set_theme
from .widgets.agenda_view import AgendaView
from .widgets.cli_console import CliConsole
from .widgets.editor_tabs import EditorTabs
from .widgets.facts_view import FactsView
from .widgets.find_replace_dialog import FindReplaceDialog
from .widgets.settings_dialog import SettingsDialog

_WINDOW_GEOMETRY_KEY = "window/geometry"
_LAST_DIRECTORY_KEY = "files/last-directory"
_AUTOCOMPLETE_KEY = "ui/autocomplete"


class MainWindow(QMainWindow):
    def __init__(self, engine: Engine, settings: QSettings | None = None, parent=None) -> None:
        super().__init__(parent)
        self._engine = engine
        self._settings = settings if settings is not None else QSettings()
        self._stepping = False
        self._last_rule: str | None = None
        self._console_pending = False
        self._pending_batch_name: str | None = None
        self._find_dialog: FindReplaceDialog | None = None

        self._tabs = EditorTabs(self)
        self._autocomplete_enabled = self._settings.value(
            _AUTOCOMPLETE_KEY, True, type=bool
        )
        self._tabs.set_autocomplete_enabled(self._autocomplete_enabled)
        self.setCentralWidget(self._tabs)

        self._console = CliConsole(self, settings=self._settings)
        output_container = QWidget(self)
        output_layout = QVBoxLayout(output_container)
        output_layout.setContentsMargins(0, 0, 0, 0)
        output_layout.setSpacing(0)
        output_layout.addWidget(self._console, 1)

        self._output_dock = QDockWidget(self.tr("Output"), self)
        self._output_dock.setObjectName("output-dock")
        self._output_dock.setWidget(output_container)
        self.addDockWidget(Qt.DockWidgetArea.BottomDockWidgetArea, self._output_dock)

        self._facts_view = FactsView(self)
        self._facts_dock = QDockWidget(self.tr("Facts"), self)
        self._facts_dock.setObjectName("facts-dock")
        self._facts_dock.setWidget(self._facts_view)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self._facts_dock)

        self._agenda_view = AgendaView(self)
        self._agenda_dock = QDockWidget(self.tr("Agenda"), self)
        self._agenda_dock.setObjectName("agenda-dock")
        self._agenda_dock.setWidget(self._agenda_view)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self._agenda_dock)
        self.splitDockWidget(self._facts_dock, self._agenda_dock, Qt.Orientation.Vertical)
        self.resizeDocks([self._output_dock], [240], Qt.Orientation.Vertical)
        self.resizeDocks([self._facts_dock, self._agenda_dock], [300, 300], Qt.Orientation.Horizontal)

        self._repl_shortcut = QShortcut(QKeySequence("Ctrl+L"), self)
        self._repl_shortcut.activated.connect(self._console.focus_input)

        self._create_actions()
        self._create_menus()
        self._create_toolbar()

        self._engine.output.connect(self._console.append_output)
        self._engine.error.connect(self._console.append_error)
        self._engine.run_started.connect(self._on_run_started)
        self._engine.run_finished.connect(self._on_run_finished)
        self._engine.run_paused.connect(self._on_run_paused)
        self._engine.run_failed.connect(self._on_run_failed)
        self._engine.run_stopped.connect(self._on_run_stopped)
        self._engine.rule_highlighted.connect(self._on_rule_highlighted)
        self._engine.input_requested.connect(self._on_input_requested)
        self._engine.console_command_finished.connect(self._on_console_command_finished)
        self._console.commandSubmitted.connect(self._repl_submit)
        self._console.inputProvided.connect(self._provide_console_input)
        self._facts_view.refreshRequested.connect(self.refresh_views)
        self._facts_view.retractRequested.connect(self._retract_fact)
        self._agenda_view.refreshRequested.connect(self.refresh_views)
        self._tabs.currentDocumentChanged.connect(self._on_current_document_changed)
        self._tabs.closeRequested.connect(self._close_tab)
        self._tabs.documentStateChanged.connect(self._update_title)

        restored = self._restore_session()
        if restored:
            self.statusBar().showMessage(
                trn(
                    self,
                    "Restored %1 tab from the last session",
                    "Restored %1 tabs from the last session",
                    restored,
                ),
                5000,
            )
        else:
            self.statusBar().showMessage(self.tr("Ready"))
        self._console.append_output(
            self.tr("CLIPS GUI ready. Engine output will appear here.") + "\n"
        )
        self.refresh_views()
        self._update_title()
        self._restore_window_state()

    # -- actions -----------------------------------------------------------

    def _action(self, text: str, slot, shortcut=None, icon=None) -> QAction:
        action = QAction(text, self)
        if shortcut is not None:
            action.setShortcut(shortcut)
        if icon is not None:
            action.setIcon(icon)
        action.triggered.connect(slot)
        return action

    def _create_actions(self) -> None:
        style = self.style()
        self._new_action = self._action(
            self.tr("&New"),
            self._new_file,
            QKeySequence(QKeySequence.StandardKey.New),
            style.standardIcon(QStyle.StandardPixmap.SP_FileIcon),
        )
        self._open_action = self._action(
            self.tr("&Open..."),
            self._open_file,
            QKeySequence(QKeySequence.StandardKey.Open),
            style.standardIcon(QStyle.StandardPixmap.SP_DialogOpenButton),
        )
        self._save_action = self._action(
            self.tr("&Save"),
            self._save_file,
            QKeySequence(QKeySequence.StandardKey.Save),
            style.standardIcon(QStyle.StandardPixmap.SP_DialogSaveButton),
        )
        self._save_as_action = self._action(
            self.tr("Save &As..."),
            self._save_file_as,
            QKeySequence(QKeySequence.StandardKey.SaveAs),
        )
        self._close_tab_action = self._action(
            self.tr("&Close Tab"), self._close_current_tab, QKeySequence("Ctrl+W")
        )
        self._close_all_tabs_action = self._action(
            self.tr("Close &All Tabs"), self._close_all_tabs, QKeySequence("Ctrl+Shift+W")
        )
        self._next_tab_action = self._action(
            self.tr("&Next Tab"), self._next_tab, QKeySequence("Ctrl+Tab")
        )
        self._previous_tab_action = self._action(
            self.tr("&Previous Tab"), self._previous_tab, QKeySequence("Ctrl+Shift+Tab")
        )
        self._exit_action = self._action(
            self.tr("E&xit"), self.close, QKeySequence(QKeySequence.StandardKey.Quit)
        )

        self._undo_action = self._action(
            self.tr("&Undo"), self._undo, QKeySequence(QKeySequence.StandardKey.Undo)
        )
        self._redo_action = self._action(
            self.tr("&Redo"), self._redo, QKeySequence(QKeySequence.StandardKey.Redo)
        )
        self._cut_action = self._action(
            self.tr("Cu&t"), self._cut, QKeySequence(QKeySequence.StandardKey.Cut)
        )
        self._copy_action = self._action(
            self.tr("&Copy"), self._copy, QKeySequence(QKeySequence.StandardKey.Copy)
        )
        self._paste_action = self._action(
            self.tr("&Paste"), self._paste, QKeySequence(QKeySequence.StandardKey.Paste)
        )
        self._find_action = self._action(
            self.tr("&Find..."),
            self._show_find,
            QKeySequence(QKeySequence.StandardKey.Find),
        )
        self._replace_action = self._action(
            self.tr("&Replace..."),
            self._show_replace,
            QKeySequence(QKeySequence.StandardKey.Replace),
        )
        self._select_all_action = self._action(
            self.tr("Select &All"),
            self._select_all,
            QKeySequence(QKeySequence.StandardKey.SelectAll),
        )
        self._save_output_action = self._action(
            self.tr("Save &Output..."), self._save_output
        )

        self._load_action = self._action(
            self.tr("L&oad Buffer"),
            self._load_into_clips,
            QKeySequence("Ctrl+Return"),
            style.standardIcon(QStyle.StandardPixmap.SP_DialogApplyButton),
        )
        self._load_file_action = self._action(
            self.tr("Load &File..."),
            self._load_file_into_clips,
            QKeySequence("Ctrl+Shift+O"),
            style.standardIcon(QStyle.StandardPixmap.SP_DialogOpenButton),
        )
        self._batch_load_action = self._action(
            self.tr("&Batch Load File..."),
            self._batch_load_file_into_clips,
            QKeySequence("Ctrl+Shift+B"),
        )
        self._run_action = self._action(
            self.tr("&Run"),
            self._run_clips,
            QKeySequence("F5"),
            style.standardIcon(QStyle.StandardPixmap.SP_MediaPlay),
        )
        self._pause_action = self._action(
            self.tr("&Pause"),
            self._pause_clips,
            QKeySequence("Shift+F5"),
            style.standardIcon(QStyle.StandardPixmap.SP_MediaPause),
        )
        self._pause_action.setEnabled(False)
        self._step_action = self._action(
            self.tr("S&tep"), self._step_clips, QKeySequence("F10")
        )
        self._watch_rules_action = self._action(
            self.tr("Watch &Rules"), lambda checked: self._set_watch("rules", checked)
        )
        self._watch_facts_action = self._action(
            self.tr("Watch &Facts"), lambda checked: self._set_watch("facts", checked)
        )
        self._watch_activations_action = self._action(
            self.tr("Watch &Activations"),
            lambda checked: self._set_watch("activations", checked),
        )
        for watch_action in (
            self._watch_rules_action,
            self._watch_facts_action,
            self._watch_activations_action,
        ):
            watch_action.setCheckable(True)
        self._breakpoint_action = self._action(
            self.tr("Set &Breakpoint..."), self._set_breakpoint
        )
        self._remove_breakpoint_action = self._action(
            self.tr("&Remove Breakpoint..."), self._remove_breakpoint
        )
        self._remove_all_breakpoints_action = self._action(
            self.tr("Remove &All Breakpoints"), self._remove_all_breakpoints
        )
        self._matches_action = self._action(
            self.tr("Show &Matches..."), self._show_matches
        )

        self._reset_action = self._action(
            self.tr("&Reset"), self._reset_engine, QKeySequence("Ctrl+Shift+R")
        )
        self._clear_engine_action = self._action(
            self.tr("&Clear Engine"), self._clear_engine, QKeySequence("Ctrl+Shift+C")
        )
        self._clear_working_memory_action = self._action(
            self.tr("Clear &Working Memory"),
            self._clear_working_memory,
            QKeySequence("Ctrl+Shift+M"),
        )
        self._clear_console_action = self._action(
            self.tr("Clear C&onsole"), self._console.clear
        )
        self._settings_action = self._action(
            self.tr("&Settings..."), self._show_settings
        )

        self._idle_only_actions = (
            self._load_action,
            self._load_file_action,
            self._batch_load_action,
            self._run_action,
            self._step_action,
            self._reset_action,
            self._clear_engine_action,
            self._clear_working_memory_action,
            self._breakpoint_action,
            self._remove_breakpoint_action,
            self._remove_all_breakpoints_action,
            self._matches_action,
            self._watch_rules_action,
            self._watch_facts_action,
            self._watch_activations_action,
            self._settings_action,
        )

    def _create_menus(self) -> None:
        file_menu = self.menuBar().addMenu(self.tr("&File"))
        file_menu.addAction(self._new_action)
        file_menu.addAction(self._open_action)
        file_menu.addSeparator()
        file_menu.addAction(self._save_action)
        file_menu.addAction(self._save_as_action)
        file_menu.addSeparator()
        file_menu.addAction(self._close_tab_action)
        file_menu.addAction(self._close_all_tabs_action)
        file_menu.addSeparator()
        file_menu.addAction(self._settings_action)
        file_menu.addSeparator()
        file_menu.addAction(self._exit_action)

        edit_menu = self.menuBar().addMenu(self.tr("&Edit"))
        edit_menu.addAction(self._undo_action)
        edit_menu.addAction(self._redo_action)
        edit_menu.addSeparator()
        edit_menu.addAction(self._cut_action)
        edit_menu.addAction(self._copy_action)
        edit_menu.addAction(self._paste_action)
        edit_menu.addSeparator()
        edit_menu.addAction(self._find_action)
        edit_menu.addAction(self._replace_action)
        edit_menu.addSeparator()
        edit_menu.addAction(self._select_all_action)
        edit_menu.addSeparator()
        edit_menu.addAction(self._save_output_action)

        clips_menu = self.menuBar().addMenu(self.tr("&CLIPS"))
        clips_menu.addAction(self._load_action)
        clips_menu.addAction(self._load_file_action)
        clips_menu.addAction(self._batch_load_action)
        clips_menu.addSeparator()
        clips_menu.addAction(self._run_action)
        clips_menu.addAction(self._pause_action)
        clips_menu.addSeparator()
        clips_menu.addAction(self._reset_action)
        clips_menu.addAction(self._clear_engine_action)
        clips_menu.addAction(self._clear_working_memory_action)

        debug_menu = self.menuBar().addMenu(self.tr("&Debug"))
        debug_menu.addAction(self._step_action)
        debug_menu.addSeparator()
        watch_menu = debug_menu.addMenu(self.tr("&Watch"))
        watch_menu.addAction(self._watch_rules_action)
        watch_menu.addAction(self._watch_facts_action)
        watch_menu.addAction(self._watch_activations_action)
        debug_menu.addSeparator()
        debug_menu.addAction(self._breakpoint_action)
        debug_menu.addAction(self._remove_breakpoint_action)
        debug_menu.addAction(self._remove_all_breakpoints_action)
        debug_menu.addSeparator()
        debug_menu.addAction(self._matches_action)

        view_menu = self.menuBar().addMenu(self.tr("&View"))
        view_menu.addAction(self._output_dock.toggleViewAction())
        view_menu.addAction(self._facts_dock.toggleViewAction())
        view_menu.addAction(self._agenda_dock.toggleViewAction())
        view_menu.addSeparator()
        view_menu.addAction(self._next_tab_action)
        view_menu.addAction(self._previous_tab_action)
        view_menu.addSeparator()
        view_menu.addAction(self._clear_console_action)
        view_menu.addSeparator()

        language_menu = view_menu.addMenu(self.tr("&Language"))
        self._language_group = QActionGroup(self)
        current_language = get_language(self._settings)
        for code, label in (
            ("system", self.tr("System default")),
            ("en", "English"),
            ("es", "Español"),
            ("ca", "Català"),
        ):
            language_action = QAction(label, self)
            language_action.setCheckable(True)
            language_action.setChecked(code == current_language)
            language_action.triggered.connect(
                lambda _checked=False, selected=code: self._change_language(selected)
            )
            self._language_group.addAction(language_action)
            language_menu.addAction(language_action)

        theme_menu = view_menu.addMenu(self.tr("&Theme"))
        self._theme_group = QActionGroup(self)
        current_theme = get_theme(self._settings)
        for theme, label in (
            (LIGHT, self.tr("&Light Mode")),
            (DARK, self.tr("&Dark Mode")),
        ):
            theme_action = QAction(label, self)
            theme_action.setCheckable(True)
            theme_action.setChecked(theme == current_theme)
            theme_action.triggered.connect(
                lambda _checked=False, selected=theme: self._change_theme(selected)
            )
            self._theme_group.addAction(theme_action)
            theme_menu.addAction(theme_action)

        self._autocomplete_action = QAction(self.tr("&Autocomplete"), self)
        self._autocomplete_action.setCheckable(True)
        self._autocomplete_action.setChecked(self._autocomplete_enabled)
        self._autocomplete_action.toggled.connect(self._toggle_autocomplete)
        view_menu.addAction(self._autocomplete_action)

        help_menu = self.menuBar().addMenu(self.tr("&Help"))
        about_action = self._action(self.tr("&About CLIPS GUI"), self._show_about)
        help_menu.addAction(about_action)

    def _create_toolbar(self) -> None:
        toolbar = QToolBar(self.tr("Main"), self)
        toolbar.setObjectName("main-toolbar")
        toolbar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        toolbar.addAction(self._open_action)
        toolbar.addAction(self._save_action)
        toolbar.addSeparator()
        toolbar.addAction(self._load_action)
        toolbar.addSeparator()
        toolbar.addAction(self._run_action)
        toolbar.addAction(self._step_action)
        toolbar.addAction(self._pause_action)
        toolbar.addAction(self._reset_action)
        self.addToolBar(toolbar)

    # -- tab management ----------------------------------------------------

    def _file_filter(self) -> str:
        return self.tr("CLIPS files (*.clp *.lisp);;All files (*)")

    def _new_file(self) -> None:
        self._tabs.add_document()

    def _open_file(self) -> None:
        file_names, _ = QFileDialog.getOpenFileNames(
            self, self.tr("Open CLIPS files"), self._start_directory(), self._file_filter()
        )
        for file_name in file_names:
            self._remember_directory(file_name)
            self._open_path(Path(file_name))

    def _open_path(self, path: Path) -> None:
        existing = self._tabs.find_by_path(path)
        if existing is not None:
            self._tabs.setCurrentIndex(self._tabs.index_of(existing))
            return
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            QMessageBox.critical(
                self,
                self.tr("Open failed"),
                tr_args(self.tr("Could not open %1:\n%2"), path, exc),
            )
            return
        self._tabs.add_document(text, path)

    def _save_file(self) -> bool:
        document = self._tabs.current_document()
        return self._save_document(document) if document is not None else False

    def _save_document(self, document: EditorDocument) -> bool:
        if document.path is None:
            return self._save_document_as(document)
        return self._write_to(document, document.path)

    def _save_file_as(self) -> bool:
        document = self._tabs.current_document()
        return self._save_document_as(document) if document is not None else False

    def _save_document_as(self, document: EditorDocument) -> bool:
        start = str(document.path) if document.path is not None else ""
        file_name, _ = QFileDialog.getSaveFileName(
            self, self.tr("Save CLIPS file"), start, self._file_filter()
        )
        if not file_name:
            return False
        path = Path(file_name)
        if not path.suffix:
            path = path.with_suffix(".clp")
        return self._write_to(document, path)

    def _write_to(self, document: EditorDocument, path: Path) -> bool:
        try:
            path.write_text(document.editor.toPlainText(), encoding="utf-8")
        except OSError as exc:
            QMessageBox.critical(
                self,
                self.tr("Save failed"),
                tr_args(self.tr("Could not save %1:\n%2"), path, exc),
            )
            return False
        document.set_path(path)
        document.editor.document().setModified(False)
        self._update_title()
        return True

    def _close_tab(self, index: int) -> None:
        document = self._tabs.document_at(index)
        if document is None:
            return
        if not self._maybe_save(document):
            return
        self._tabs.remove_document(index)
        self._update_title()

    def _close_current_tab(self) -> None:
        self._close_tab(self._tabs.currentIndex())

    def _close_all_tabs(self) -> None:
        for document in self._tabs.documents():
            if not self._maybe_save(document):
                return
        self._tabs.clear_documents()
        self._update_title()

    def _next_tab(self) -> None:
        count = self._tabs.count()
        if count > 1:
            self._tabs.setCurrentIndex((self._tabs.currentIndex() + 1) % count)

    def _previous_tab(self) -> None:
        count = self._tabs.count()
        if count > 1:
            self._tabs.setCurrentIndex((self._tabs.currentIndex() - 1) % count)

    def _change_language(self, code: str) -> None:
        set_language(self._settings, code)
        self.statusBar().showMessage(self.tr("Restart to apply the language change"), 8000)

    def _change_theme(self, theme: str) -> None:
        set_theme(self._settings, theme)
        app = QApplication.instance()
        if app is None:
            return
        apply_theme(app, theme)
        dark = theme == DARK
        self._console.set_dark(dark)
        for document in self._tabs.documents():
            document.editor.set_dark(dark)

    def _toggle_autocomplete(self, enabled: bool) -> None:
        self._autocomplete_enabled = enabled
        self._tabs.set_autocomplete_enabled(enabled)
        self._settings.setValue(_AUTOCOMPLETE_KEY, enabled)

    # -- file state --------------------------------------------------------

    def _update_title(self) -> None:
        document = self._tabs.current_document()
        if document is not None:
            self.setWindowTitle(f"{document.name}[*] - CLIPS GUI {__version__}")
            self.setWindowModified(document.is_modified)
        else:
            self.setWindowTitle(f"CLIPS GUI {__version__}")
            self.setWindowModified(False)

    def _on_current_document_changed(self) -> None:
        self._clear_rule_highlights()
        self._update_title()

    def _maybe_save(self, document: EditorDocument | None = None) -> bool:
        """Ask the user about unsaved changes; return False to cancel."""
        if document is None:
            document = self._tabs.current_document()
        if document is None or not document.is_modified:
            return True
        answer = QMessageBox.warning(
            self,
            self.tr("Unsaved changes"),
            tr_args(self.tr("%1 has unsaved changes. Save them now?"), document.name),
            QMessageBox.StandardButton.Save
            | QMessageBox.StandardButton.Discard
            | QMessageBox.StandardButton.Cancel,
        )
        if answer == QMessageBox.StandardButton.Save:
            return self._save_document(document)
        return answer == QMessageBox.StandardButton.Discard

    # -- session -----------------------------------------------------------

    def _restore_session(self) -> int:
        """Reopen the tabs saved by the previous session; return how many."""
        entries, current_index = load_session(self._settings)
        restored = 0
        restored_current: EditorDocument | None = None
        for index, entry in enumerate(entries):
            document = self._restore_tab(entry)
            if document is None:
                continue
            cursor = document.editor.textCursor()
            cursor.setPosition(min(entry.cursor, len(document.editor.toPlainText())))
            document.editor.setTextCursor(cursor)
            restored += 1
            if index == current_index:
                restored_current = document
        if restored_current is not None:
            self._tabs.setCurrentIndex(self._tabs.index_of(restored_current))
        return restored

    def _restore_tab(self, entry: SessionTab) -> EditorDocument | None:
        """Recreate one saved tab, preferring the saved buffer text."""
        if entry.path is None:
            document = self._tabs.add_document(entry.text)
            if entry.text:
                document.editor.document().setModified(True)
            return document
        path = Path(entry.path)
        if self._tabs.find_by_path(path) is not None:
            return None
        try:
            disk_text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            if not entry.text:
                return None
            # The file is gone: keep the buffer as an untitled tab.
            document = self._tabs.add_document(entry.text)
            document.editor.document().setModified(True)
            return document
        if entry.modified and entry.text:
            document = self._tabs.add_document(entry.text, path)
            document.editor.document().setModified(True)
            return document
        return self._tabs.add_document(disk_text, path)

    def _restore_window_state(self) -> None:
        """Restore the window geometry from the previous session."""
        geometry = self._settings.value(_WINDOW_GEOMETRY_KEY)
        if geometry is None or not self.restoreGeometry(geometry):
            self.resize(1000, 720)

    def _save_window_state(self) -> None:
        self._settings.setValue(_WINDOW_GEOMETRY_KEY, self.saveGeometry())

    def _start_directory(self) -> str:
        """Initial directory for file-loading dialogs."""
        stored = self._settings.value(_LAST_DIRECTORY_KEY)
        if stored and Path(str(stored)).is_dir():
            return str(stored)
        current = self._tabs.current_document()
        if current is not None and current.path is not None:
            return str(current.path.parent)
        return ""

    def _remember_directory(self, file_name: str) -> None:
        if file_name:
            self._settings.setValue(_LAST_DIRECTORY_KEY, str(Path(file_name).parent))

    def _save_session(self) -> None:
        tabs = []
        for document in self._tabs.documents():
            path = str(document.path) if document.path is not None else None
            modified = document.is_modified
            # Unmodified file tabs are reloaded from disk; only buffers that
            # differ from their file (or have no file) need their text stored.
            text = document.editor.toPlainText() if path is None or modified else ""
            tabs.append(
                SessionTab(
                    path=path,
                    text=text,
                    modified=modified,
                    cursor=document.editor.textCursor().position(),
                )
            )
        save_session(self._settings, tabs, self._tabs.currentIndex())

    # -- edit delegation ---------------------------------------------------

    def _delegate_edit(self, name: str) -> None:
        editor = self._tabs.current_editor()
        if editor is not None:
            getattr(editor, name)()

    def _undo(self) -> None:
        self._delegate_edit("undo")

    def _redo(self) -> None:
        self._delegate_edit("redo")

    def _cut(self) -> None:
        self._delegate_edit("cut")

    def _copy(self) -> None:
        self._delegate_edit("copy")

    def _paste(self) -> None:
        self._delegate_edit("paste")

    def _select_all(self) -> None:
        self._delegate_edit("selectAll")

    def _show_find(self) -> None:
        self._find_replace(replace=False)

    def _show_replace(self) -> None:
        self._find_replace(replace=True)

    def _find_replace(self, replace: bool) -> None:
        if self._find_dialog is None:
            self._find_dialog = FindReplaceDialog(self._tabs.current_editor, self)
        self._find_dialog.show_for(replace)

    def _save_output(self) -> None:
        """Write the console (REPL) transcript to a text file."""
        if not self._console.toPlainText().strip():
            self.statusBar().showMessage(self.tr("Output is empty"), 3000)
            return
        start_dir = ""
        current = self._tabs.current_document()
        if current is not None and current.path is not None:
            start_dir = str(current.path.parent)
        file_name, _ = QFileDialog.getSaveFileName(
            self,
            self.tr("Save output"),
            start_dir,
            self.tr("Text files (*.txt);;All files (*)"),
        )
        if not file_name:
            return
        path = Path(file_name)
        if not path.suffix:
            path = path.with_suffix(".txt")
        if self._write_output(path):
            self.statusBar().showMessage(
                tr_args(self.tr("Output saved to %1"), path), 5000
            )

    def _write_output(self, path: Path) -> bool:
        try:
            path.write_text(self._console.toPlainText(), encoding="utf-8")
        except OSError as exc:
            QMessageBox.critical(
                self,
                self.tr("Save failed"),
                tr_args(self.tr("Could not save %1:\n%2"), path, exc),
            )
            return False
        return True

    # -- engine commands ---------------------------------------------------

    def _load_into_clips(self) -> None:
        editor = self._tabs.current_editor()
        if editor is None:
            return
        self._clear_rule_highlights()
        text = editor.toPlainText()
        if not text.strip():
            self.statusBar().showMessage(self.tr("Editor is empty"), 3000)
            return
        document = self._tabs.current_document()
        name = document.name if document is not None else "<editor buffer>"
        self._console.echo_command(f'(load "{quote_clips_string(name)}")')
        try:
            self._engine.load_text(text)
        except EngineError as exc:
            self._console.append_error(f"{exc}\n")
            self.statusBar().showMessage(self.tr("Load failed"), 5000)
            match = re.search(r"Line (\d+)", str(exc))
            if match:
                editor.goto_line(int(match.group(1)))
        else:
            self.statusBar().showMessage(
                self.tr("CLIPS constructs loaded - Reset, then Run"), 5000
            )
            self._reset_watch_actions()
            self.refresh_views()

    def _load_file_into_clips(self) -> None:
        file_name, _ = QFileDialog.getOpenFileName(
            self, self.tr("Load CLIPS file"), self._start_directory(), self._file_filter()
        )
        if file_name:
            self._remember_directory(file_name)
            self._load_path_into_clips(Path(file_name))

    def _batch_load_file_into_clips(self) -> None:
        file_name, _ = QFileDialog.getOpenFileName(
            self,
            self.tr("Batch load CLIPS file"),
            self._start_directory(),
            self._file_filter(),
        )
        if file_name:
            self._remember_directory(file_name)
            self._batch_load_path(Path(file_name))

    def _batch_load_path(self, path: Path) -> None:
        # batch* runs silently (no prompt echo per command), which keeps prompt
        # detection reliable, and still lets (readline) inside the file read
        # stdin through the console.
        self._pending_batch_name = path.name
        self._repl_submit(f'(batch* "{quote_clips_string(str(path))}")', echo=True)

    def _load_path_into_clips(self, path: Path) -> None:
        self._console.echo_command(f'(load "{quote_clips_string(path.name)}")')
        try:
            self._engine.load_file(path)
        except EngineError as exc:
            self._console.flush_pending()
            self._console.append_error(f"{exc}\n")
            self.statusBar().showMessage(self.tr("Load failed"), 5000)
        else:
            self.statusBar().showMessage(
                tr_args(self.tr("Loaded %1 into CLIPS"), path.name), 5000
            )
            self._reset_watch_actions()
            self._clear_rule_highlights()
            self.refresh_views()

    def _reset_engine(self) -> None:
        self._console.echo_command("(reset)")
        try:
            self._engine.reset()
        except EngineError as exc:
            self._console.append_error(f"{exc}\n")
            self.statusBar().showMessage(self.tr("Reset failed"), 5000)
        else:
            self.statusBar().showMessage(self.tr("Engine reset"), 5000)
            self._clear_rule_highlights()
            self.refresh_views()

    def _clear_engine(self) -> None:
        self._console.echo_command("(clear)")
        try:
            self._engine.clear()
        except EngineError as exc:
            self._console.append_error(f"{exc}\n")
            self.statusBar().showMessage(self.tr("Clear failed"), 5000)
        else:
            self.statusBar().showMessage(self.tr("Engine cleared"), 5000)
            self._clear_rule_highlights()
            self._reset_watch_actions()
            self.refresh_views()

    def _clear_working_memory(self) -> None:
        try:
            facts, instances = self._engine.clear_working_memory()
        except EngineError as exc:
            self._console.append_error(f"{exc}\n")
        else:
            facts_text = trn(self, "%1 fact", "%1 facts", facts)
            instances_text = trn(self, "%1 instance", "%1 instances", instances)
            message = tr_args(
                self.tr("Working memory cleared (%1, %2)"), facts_text, instances_text
            )
            self._console.flush_pending()
            self._console.append_output(message + "\n")
            self._clear_rule_highlights()
            self.refresh_views()

    # -- running -----------------------------------------------------------

    def _run_clips(self) -> None:
        self._stepping = False
        self._clear_rule_highlights()
        self._console.echo_command("(run)")
        self._engine.run()

    def _step_clips(self) -> None:
        self._stepping = True
        self._clear_rule_highlights()
        self._console.echo_command("(run 1)")
        self._engine.run(limit=1)

    def _pause_clips(self) -> None:
        self._pause_action.setEnabled(False)
        self._engine.pause()
        self.statusBar().showMessage(self.tr("Pausing after the current chunk..."))

    def _set_running_ui(self, running: bool) -> None:
        for action in self._idle_only_actions:
            action.setEnabled(not running)
        self._pause_action.setEnabled(running)
        if running:
            self._console.set_input_enabled(False)
        else:
            self._console.end_stdin()
            self._console.set_input_enabled(True)

    def _on_run_started(self) -> None:
        self._set_running_ui(True)
        self.statusBar().showMessage(self.tr("Running..."))

    def _on_run_finished(self, exhausted: bool) -> None:
        if self._stepping:
            self._stepping = False
            message = (
                self.tr("Step finished - agenda empty")
                if exhausted
                else self.tr("Step finished - agenda not empty")
            )
            self.statusBar().showMessage(message, 8000)
        elif exhausted:
            self.statusBar().showMessage(self.tr("Run finished - agenda empty"), 8000)
        elif self._last_rule:
            self.statusBar().showMessage(
                tr_args(self.tr("Run stopped - agenda not empty, next: %1"), self._last_rule),
                8000,
            )
        else:
            self.statusBar().showMessage(self.tr("Run stopped - agenda not empty"), 8000)

    def _on_run_paused(self) -> None:
        if self._last_rule:
            message = tr_args(self.tr("Run paused - next: %1"), self._last_rule)
        else:
            message = self.tr("Run paused")
        self.statusBar().showMessage(message, 8000)

    def _on_rule_highlighted(self, rule: str) -> None:
        self._last_rule = rule
        editor = self._tabs.current_editor()
        if editor is not None:
            editor.highlight_rule(rule)
        self.statusBar().showMessage(tr_args(self.tr("Current rule: %1"), rule))

    def _clear_rule_highlights(self) -> None:
        self._last_rule = None
        for document in self._tabs.documents():
            document.editor.clear_rule_highlight()

    def _on_run_failed(self, message: str) -> None:
        self._console.append_error(f"{message}\n")
        self.statusBar().showMessage(self.tr("Run failed"), 8000)

    def _on_run_stopped(self) -> None:
        self._set_running_ui(False)
        self.refresh_views()

    # -- views and REPL ----------------------------------------------------

    def _repl_submit(self, command: str, echo: bool = False) -> None:
        if self._console_pending:
            return
        if echo:
            self._console.echo_command(command)
        self._console_pending = True
        self._set_console_busy(True)
        try:
            self._engine.eval_text_async(command)
        except EngineError as exc:
            self._console_pending = False
            self._set_console_busy(False)
            self._console.append_error(f"{exc}\n")

    def _on_input_requested(self) -> None:
        self._console.begin_stdin()
        self._console.focus_input()
        self.statusBar().showMessage(self.tr("CLIPS is waiting for input"))

    def _provide_console_input(self, line: str) -> None:
        self._engine.provide_input(line)

    def _on_console_command_finished(self, output: str, error: str) -> None:
        self._console_pending = False
        self._console.flush_pending()
        if error:
            self._console.append_error(f"{error}\n")
        elif output:
            text = output if output.endswith("\n") else output + "\n"
            if has_error_marker(output):
                self._console.append_error(text)
            else:
                self._console.append_output(text)
        batch_name, self._pending_batch_name = self._pending_batch_name, None
        self._set_console_busy(False)
        if batch_name is not None:
            if error or (output and has_error_marker(output)):
                self.statusBar().showMessage(self.tr("Batch load failed"), 5000)
            else:
                self.statusBar().showMessage(
                    tr_args(self.tr("Batch file executed: %1"), batch_name), 5000
                )
                self._clear_rule_highlights()
                self._reset_watch_actions()
        self.refresh_views()

    def _set_console_busy(self, busy: bool) -> None:
        for action in self._idle_only_actions:
            action.setEnabled(not busy)
        self._pause_action.setEnabled(busy)
        if busy:
            self._console.set_input_enabled(False)
        else:
            self._console.end_stdin()
            self._console.set_input_enabled(True)

    def _retract_fact(self, index: int) -> None:
        try:
            self._engine.retract_fact(index)
        except EngineError as exc:
            self._console.append_error(f"{exc}\n")
        else:
            self.refresh_views()

    # -- debugging ---------------------------------------------------------

    def _set_watch(self, kind: str, enabled: bool) -> None:
        command = "watch" if enabled else "unwatch"
        self._console.echo_command(f"({command} {kind})")
        try:
            self._engine.set_watch(kind, enabled)
        except EngineError as exc:
            self._console.append_error(f"{exc}\n")

    def _reset_watch_actions(self) -> None:
        for action in (
            self._watch_rules_action,
            self._watch_facts_action,
            self._watch_activations_action,
        ):
            action.setChecked(False)

    def _choose_rule(self, title: str) -> str | None:
        try:
            rules = self._engine.rule_names()
        except EngineError as exc:
            self._console.append_error(f"{exc}\n")
            return None
        if not rules:
            self.statusBar().showMessage(self.tr("No rules are loaded"), 5000)
            return None
        rule, accepted = QInputDialog.getItem(self, title, self.tr("Rule:"), rules, 0, False)
        return rule if accepted else None

    def _set_breakpoint(self) -> None:
        rule = self._choose_rule(self.tr("Set Breakpoint"))
        if rule is not None:
            self._repl_submit(f"(set-break {rule})", echo=True)

    def _remove_breakpoint(self) -> None:
        rule = self._choose_rule(self.tr("Remove Breakpoint"))
        if rule is not None:
            self._repl_submit(f"(remove-break {rule})", echo=True)

    def _remove_all_breakpoints(self) -> None:
        self._repl_submit("(remove-break)", echo=True)

    def _show_matches(self) -> None:
        rule = self._choose_rule(self.tr("Show Matches"))
        if rule is not None:
            self._repl_submit(f"(matches {rule})", echo=True)

    def refresh_views(self) -> None:
        """Rebuild the fact browser and agenda viewer from the engine."""
        if self._engine.is_running:
            return
        try:
            facts = self._engine.facts()
            activations = self._engine.agenda()
        except EngineError:
            return
        self._facts_view.refresh(facts)
        self._agenda_view.refresh(activations)
        self._facts_dock.setWindowTitle(
            tr_args(self.tr("Facts (%1)"), len(facts))
        )
        self._agenda_dock.setWindowTitle(
            tr_args(self.tr("Agenda (%1)"), len(activations))
        )

    def _show_about(self) -> None:
        QMessageBox.about(
            self,
            self.tr("About CLIPS GUI"),
            tr_args(
                self.tr(
                    "CLIPS GUI %1\n\nA native desktop front end for the CLIPS expert system "
                    "engine, built with PySide6 and the CLIPS interpreter."
                ),
                __version__,
            ),
        )

    def _show_settings(self) -> None:
        dialog = SettingsDialog(self._engine.binary, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        binary = dialog.binary()
        self._settings.setValue("engine/binary", binary or "")
        self._settings.sync()
        try:
            self._engine.set_binary(binary or find_clips_binary(self._settings))
        except EngineError as exc:
            self._console.append_error(f"{exc}\n")
            return
        self._console.append_output(self.tr("CLIPS interpreter updated.") + "\n")
        self.refresh_views()

    def closeEvent(self, event) -> None:  # noqa: N802 (Qt override)
        self._engine.shutdown()
        for document in self._tabs.documents():
            if not self._maybe_save(document):
                event.ignore()
                return
        self._save_window_state()
        self._save_session()
        event.accept()
