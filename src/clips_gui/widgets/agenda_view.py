"""Agenda viewer dock widget."""

from __future__ import annotations

from PySide6.QtGui import QAction
from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHeaderView,
    QStyle,
    QTableWidget,
    QTableWidgetItem,
    QToolBar,
    QVBoxLayout,
    QWidget,
)

from ..engine import ActivationInfo


class AgendaView(QWidget):
    """Table of pending rule activations (salience + rule name)."""

    refreshRequested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._table = QTableWidget(0, 2, self)
        self._table.setHorizontalHeaderLabels([self.tr("Salience"), self.tr("Rule")])
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._table.verticalHeader().setVisible(False)
        self._table.horizontalHeader().setSectionResizeMode(
            1, QHeaderView.ResizeMode.Stretch
        )

        toolbar = QToolBar(self)
        refresh_action = QAction(self.tr("Refresh"), self)
        refresh_action.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_BrowserReload))
        refresh_action.triggered.connect(self.refreshRequested)
        toolbar.addAction(refresh_action)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(toolbar)
        layout.addWidget(self._table, 1)

    def refresh(self, activations: list[ActivationInfo]) -> None:
        """Rebuild the table from an agenda snapshot."""
        self._table.setRowCount(len(activations))
        for row, activation in enumerate(activations):
            self._table.setItem(row, 0, QTableWidgetItem(str(activation.salience)))
            self._table.setItem(row, 1, QTableWidgetItem(activation.rule))
