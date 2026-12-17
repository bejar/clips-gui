"""Fact browser dock widget."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QAbstractItemView,
    QStyle,
    QToolBar,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..engine import FactInfo


class FactsView(QWidget):
    """Tree of the engine's facts, grouped by template.

    The widget only displays snapshots; retracting and refreshing are
    requested through signals so the window can talk to the engine.
    """

    refreshRequested = Signal()
    retractRequested = Signal(int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._tree = QTreeWidget(self)
        self._tree.setColumnCount(2)
        self._tree.setHeaderLabels([self.tr("Index"), self.tr("Fact")])
        self._tree.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._tree.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._tree.header().setStretchLastSection(True)
        self._tree.header().resizeSection(0, 60)

        toolbar = QToolBar(self)
        refresh_action = QAction(self.tr("Refresh"), self)
        refresh_action.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_BrowserReload))
        refresh_action.triggered.connect(self.refreshRequested)
        toolbar.addAction(refresh_action)

        self._retract_action = QAction(self.tr("Retract"), self)
        self._retract_action.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_TrashIcon))
        self._retract_action.setEnabled(False)
        self._retract_action.triggered.connect(self._request_retract)
        toolbar.addAction(self._retract_action)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(toolbar)
        layout.addWidget(self._tree, 1)

        self._tree.itemSelectionChanged.connect(self._on_selection_changed)

    def refresh(self, facts: list[FactInfo]) -> None:
        """Rebuild the tree from a fact snapshot."""
        self._tree.clear()
        grouped: dict[str, list[FactInfo]] = {}
        for fact in facts:
            grouped.setdefault(fact.template, []).append(fact)

        for template_name in sorted(grouped):
            entries = grouped[template_name]
            group = QTreeWidgetItem([template_name, f"{len(entries)} fact(s)"])
            self._tree.addTopLevelItem(group)
            for fact in entries:
                child = QTreeWidgetItem([str(fact.index), fact.content])
                child.setData(0, Qt.ItemDataRole.UserRole, fact.index)
                group.addChild(child)
            group.setExpanded(True)

        self._retract_action.setEnabled(False)

    def _on_selection_changed(self) -> None:
        self._retract_action.setEnabled(self._selected_fact_index() is not None)

    def _selected_fact_index(self) -> int | None:
        item = self._tree.currentItem()
        if item is None:
            return None
        data = item.data(0, Qt.ItemDataRole.UserRole)
        return int(data) if data is not None else None

    def _request_retract(self) -> None:
        index = self._selected_fact_index()
        if index is not None:
            self.retractRequested.emit(index)
