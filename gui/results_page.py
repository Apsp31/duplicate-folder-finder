from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSplitter,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)
from PySide6.QtCore import Qt

from core.comparator import DuplicateGroup, DuplicatePair
from gui.detail_dialog import DetailDialog


def _fmt_size(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024:
            return f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} PB"


class ResultsPage(QWidget):
    trash_updated = Signal()

    def __init__(self):
        super().__init__()
        self._groups: list[DuplicateGroup] = []
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QHBoxLayout(self)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        layout.addWidget(splitter)

        # ── Left: group list ──────────────────────────────────────────────────
        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.addWidget(QLabel("Duplicate groups:"))
        self._group_list = QListWidget()
        self._group_list.currentRowChanged.connect(self._on_group_changed)
        left_layout.addWidget(self._group_list)
        splitter.addWidget(left)

        # ── Right: detail ─────────────────────────────────────────────────────
        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)

        right_layout.addWidget(QLabel("Folders in selected group:"))
        self._folder_tree = QTreeWidget()
        self._folder_tree.setHeaderLabels(["Path", "Files", "Size"])
        self._folder_tree.setColumnWidth(0, 480)
        right_layout.addWidget(self._folder_tree)

        right_layout.addWidget(QLabel("Matching pairs (select one to resolve):"))
        self._pair_list = QListWidget()
        self._pair_list.currentRowChanged.connect(self._on_pair_changed)
        right_layout.addWidget(self._pair_list)

        self._resolve_btn = QPushButton("Resolve selected pair…")
        self._resolve_btn.setEnabled(False)
        self._resolve_btn.setMinimumHeight(32)
        self._resolve_btn.clicked.connect(self._resolve)
        right_layout.addWidget(self._resolve_btn)

        splitter.addWidget(right)
        splitter.setSizes([320, 880])

    # ── Public ────────────────────────────────────────────────────────────────

    def set_groups(self, groups: list[DuplicateGroup]) -> None:
        self._groups = groups
        self._group_list.clear()
        for i, g in enumerate(groups):
            sim = f"{g.best_similarity * 100:.0f}%"
            text = (
                f"Group {i + 1}  —  {len(g.folders)} folders  "
                f"·  {sim} match  ·  {_fmt_size(g.total_size)}"
            )
            self._group_list.addItem(text)
        if groups:
            self._group_list.setCurrentRow(0)

    # ── Slots ─────────────────────────────────────────────────────────────────

    def _on_group_changed(self, row: int) -> None:
        self._folder_tree.clear()
        self._pair_list.clear()
        self._resolve_btn.setEnabled(False)

        if row < 0 or row >= len(self._groups):
            return
        group = self._groups[row]

        for fp in group.folders:
            item = QTreeWidgetItem([
                str(fp.path),
                str(fp.file_count),
                _fmt_size(fp.total_size),
            ])
            self._folder_tree.addTopLevelItem(item)
        self._folder_tree.resizeColumnToContents(1)
        self._folder_tree.resizeColumnToContents(2)

        for pair in group.pairs:
            a_name = pair.folder_a.path.name or str(pair.folder_a.path)
            b_name = pair.folder_b.path.name or str(pair.folder_b.path)
            sim = f"{pair.similarity * 100:.1f}%"
            text = (
                f"{a_name}  ↔  {b_name}   "
                f"[{sim}]  —  {len(pair.common)} common, "
                f"+{len(pair.only_in_a)} only-A, "
                f"+{len(pair.only_in_b)} only-B"
            )
            self._pair_list.addItem(text)

    def _on_pair_changed(self, row: int) -> None:
        self._resolve_btn.setEnabled(row >= 0)

    def _resolve(self) -> None:
        group_row = self._group_list.currentRow()
        pair_row = self._pair_list.currentRow()
        if group_row < 0 or pair_row < 0:
            return

        group = self._groups[group_row]
        pair = group.pairs[pair_row]

        dlg = DetailDialog(pair, parent=self)
        if dlg.exec():
            trashed = dlg.trashed_path
            self.trash_updated.emit()

            # Remove every pair that references the now-trashed folder.
            for g in self._groups:
                g.pairs = [
                    p for p in g.pairs
                    if p.folder_a.path != trashed and p.folder_b.path != trashed
                ]
                g.folders = [f for f in g.folders if f.path != trashed]

            # Drop groups that are now empty or have only one folder left.
            self._groups = [g for g in self._groups if len(g.folders) >= 2 and g.pairs]

            # Rebuild both lists, preserving selection on the current group if possible.
            old_row = group_row
            self._group_list.blockSignals(True)
            self._group_list.clear()
            for i, g in enumerate(self._groups):
                sim = f"{g.best_similarity * 100:.0f}%"
                self._group_list.addItem(
                    f"Group {i + 1}  —  {len(g.folders)} folders  "
                    f"·  {sim} match  ·  {_fmt_size(g.total_size)}"
                )
            self._group_list.blockSignals(False)

            new_row = min(old_row, len(self._groups) - 1)
            if new_row >= 0:
                self._group_list.setCurrentRow(new_row)
            else:
                self._folder_tree.clear()
                self._pair_list.clear()
                self._resolve_btn.setEnabled(False)
