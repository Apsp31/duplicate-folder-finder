from datetime import datetime
from pathlib import Path

from PySide6.QtWidgets import (
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from core.trash import TrashManager


def _fmt_size(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024:
            return f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} PB"


class TrashPage(QWidget):
    def __init__(self):
        super().__init__()
        self._entries = []
        self._build_ui()
        self.refresh()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.addWidget(
            QLabel("Items moved to trash by Duplicate Folder Finder:")
        )

        self._table = QTableWidget(0, 5)
        self._table.setHorizontalHeaderLabels(
            ["Original path", "Trashed at", "Files", "Size", "ID"]
        )
        self._table.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.ResizeMode.Stretch
        )
        self._table.setColumnWidth(1, 160)
        self._table.setColumnWidth(2, 60)
        self._table.setColumnWidth(3, 80)
        self._table.setColumnHidden(4, True)  # ID column — hidden, used for lookup
        self._table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self._table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        layout.addWidget(self._table)

        btn_row = QHBoxLayout()
        self._restore_btn = QPushButton("Restore selected")
        self._restore_btn.clicked.connect(self._restore)
        self._delete_btn = QPushButton("Permanently delete selected")
        self._delete_btn.setStyleSheet("color: red;")
        self._delete_btn.clicked.connect(self._perm_delete)
        btn_row.addWidget(self._restore_btn)
        btn_row.addStretch()
        btn_row.addWidget(self._delete_btn)
        layout.addLayout(btn_row)

    # ── Public ────────────────────────────────────────────────────────────────

    def refresh(self) -> None:
        self._trash = TrashManager()
        self._entries = self._trash.list_entries()
        self._table.setRowCount(len(self._entries))
        for i, entry in enumerate(self._entries):
            dt = datetime.fromisoformat(entry.trashed_at).strftime("%Y-%m-%d  %H:%M")
            self._table.setItem(i, 0, QTableWidgetItem(entry.original_path))
            self._table.setItem(i, 1, QTableWidgetItem(dt))
            self._table.setItem(i, 2, QTableWidgetItem(str(entry.file_count)))
            self._table.setItem(i, 3, QTableWidgetItem(_fmt_size(entry.size_bytes)))
            self._table.setItem(i, 4, QTableWidgetItem(entry.id))

    # ── Slots ─────────────────────────────────────────────────────────────────

    def _selected_id(self) -> str | None:
        row = self._table.currentRow()
        if row < 0:
            return None
        item = self._table.item(row, 4)
        return item.text() if item else None

    def _restore(self) -> None:
        entry_id = self._selected_id()
        if not entry_id:
            return
        ok, msg = self._trash.restore(entry_id)
        if ok:
            QMessageBox.information(self, "Restored", f"Restored to:\n{msg}")
        else:
            QMessageBox.warning(self, "Cannot restore", msg)
        self.refresh()

    def _perm_delete(self) -> None:
        entry_id = self._selected_id()
        if not entry_id:
            return
        row = self._table.currentRow()
        path_item = self._table.item(row, 0)
        path_str = path_item.text() if path_item else "?"

        box = QMessageBox(self)
        box.setWindowTitle("Permanently delete")
        box.setText(
            f"<b>This cannot be undone.</b><br><br>"
            f"Permanently delete:<br>&nbsp;&nbsp;{path_str}"
        )
        box.setStandardButtons(
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        box.setDefaultButton(QMessageBox.StandardButton.No)
        if box.exec() == QMessageBox.StandardButton.Yes:
            self._trash.permanently_delete(entry_id)
            self.refresh()
