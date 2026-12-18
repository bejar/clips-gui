"""Settings dialog: choose the native CLIPS interpreter."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..clips_process import find_clips_binary, probe_clips_version
from ..i18n import tr_args


class SettingsDialog(QDialog):
    """Pick the CLIPS executable used by the engine."""

    def __init__(self, binary: str | None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.tr("Settings"))

        self._path_edit = QLineEdit(binary or "", self)
        browse_button = QPushButton(self.tr("&Browse..."), self)
        browse_button.clicked.connect(self._browse)
        detect_button = QPushButton(self.tr("&Detect"), self)
        detect_button.clicked.connect(self._detect)

        path_row = QHBoxLayout()
        path_row.addWidget(self._path_edit, 1)
        path_row.addWidget(browse_button)
        path_row.addWidget(detect_button)

        self._version_label = QLabel(self)
        self._path_edit.textChanged.connect(self._update_version)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel,
            self,
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(self.tr("CLIPS interpreter:"), self))
        layout.addLayout(path_row)
        layout.addWidget(self._version_label)
        layout.addStretch(1)
        layout.addWidget(buttons)

        self._update_version()
        self.resize(560, 160)

    def binary(self) -> str | None:
        text = self._path_edit.text().strip()
        return text or None

    def _browse(self) -> None:
        file_name, _ = QFileDialog.getOpenFileName(
            self, self.tr("Choose CLIPS interpreter"), "", self.tr("All files (*)")
        )
        if file_name:
            self._path_edit.setText(file_name)

    def _detect(self) -> None:
        detected = find_clips_binary()
        if detected:
            self._path_edit.setText(detected)

    def _update_version(self) -> None:
        binary = self.binary()
        if not binary:
            self._version_label.setText(self.tr("Not found - choose the CLIPS interpreter"))
            return
        version = probe_clips_version(binary)
        if version is None:
            self._version_label.setText(self.tr("Not a working CLIPS interpreter"))
        else:
            self._version_label.setText(tr_args(self.tr("CLIPS version: %1"), version))
