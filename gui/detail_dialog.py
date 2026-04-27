"""
DetailDialog — shows a three-column diff of a duplicate pair and lets the user
resolve it: Keep A, Keep B, or either with an optional merge of unique files.
"""
import shutil
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from core.comparator import DuplicatePair
from core.trash import TrashManager


def _fmt_size(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024:
            return f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} PB"


class DetailDialog(QDialog):
    def __init__(self, pair: DuplicatePair, parent=None):
        super().__init__(parent)
        self._pair = pair
        self._trash = TrashManager()
        self.trashed_path: Path | None = None  # set on accept

        self.setWindowTitle("Resolve Duplicate Pair")
        self.setMinimumSize(950, 620)
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)

        # ── Header ────────────────────────────────────────────────────────────
        sim = f"{self._pair.similarity * 100:.1f}%"
        hdr = QLabel(
            f"<b>Similarity: {sim}</b>   —   "
            f"{len(self._pair.common)} files in common, "
            f"{len(self._pair.only_in_a)} only in A, "
            f"{len(self._pair.only_in_b)} only in B"
        )
        layout.addWidget(hdr)

        # ── Three-column file view ────────────────────────────────────────────
        splitter = QSplitter(Qt.Orientation.Horizontal)

        splitter.addWidget(self._file_column(
            f"Only in A  ({len(self._pair.only_in_a)} files)",
            str(self._pair.folder_a.path),
            sorted(self._pair.only_in_a, key=lambda r: r.rel_path),
        ))
        splitter.addWidget(self._file_column(
            f"Common  ({len(self._pair.common)} files)",
            "",
            sorted(self._pair.common, key=lambda r: r.rel_path),
        ))
        splitter.addWidget(self._file_column(
            f"Only in B  ({len(self._pair.only_in_b)} files)",
            str(self._pair.folder_b.path),
            sorted(self._pair.only_in_b, key=lambda r: r.rel_path),
        ))

        layout.addWidget(splitter, stretch=1)

        # ── Action ────────────────────────────────────────────────────────────
        action_box = QGroupBox("Action")
        action_layout = QVBoxLayout(action_box)

        self._keep_a = QRadioButton(
            f"Keep A — trash B\n    A: {self._pair.folder_a.path}"
        )
        self._keep_b = QRadioButton(
            f"Keep B — trash A\n    B: {self._pair.folder_b.path}"
        )
        self._keep_a.setChecked(True)
        action_layout.addWidget(self._keep_a)
        action_layout.addWidget(self._keep_b)

        self._merge_chk = QCheckBox(
            "Merge unique files from the trashed folder into the kept folder first"
        )
        self._merge_chk.setToolTip(
            "Files that exist only in the folder being trashed will be copied\n"
            "into the kept folder (at the same relative path) before trashing.\n"
            "Files that conflict (same path, different content) are left as-is."
        )
        action_layout.addWidget(self._merge_chk)
        layout.addWidget(action_box)

        # ── Buttons ───────────────────────────────────────────────────────────
        btn_row = QHBoxLayout()
        skip_btn = QPushButton("Skip (do nothing)")
        skip_btn.clicked.connect(self.reject)
        self._apply_btn = QPushButton("Apply")
        self._apply_btn.setDefault(True)
        self._apply_btn.clicked.connect(self._apply)
        btn_row.addWidget(skip_btn)
        btn_row.addStretch()
        btn_row.addWidget(self._apply_btn)
        layout.addLayout(btn_row)

    @staticmethod
    def _file_column(title: str, subtitle: str, records) -> QWidget:
        w = QWidget()
        vl = QVBoxLayout(w)
        vl.setContentsMargins(0, 0, 0, 0)
        box = QGroupBox(title)
        bl = QVBoxLayout(box)
        lst = QListWidget()
        for r in records:
            lst.addItem(r.rel_path)
        bl.addWidget(lst)
        if subtitle:
            lbl = QLabel(subtitle)
            lbl.setWordWrap(True)
            lbl.setStyleSheet("color: grey; font-size: 10px;")
            bl.addWidget(lbl)
        vl.addWidget(box)
        return w

    # ── Resolution logic ──────────────────────────────────────────────────────

    def _apply(self) -> None:
        keep_a = self._keep_a.isChecked()
        merge = self._merge_chk.isChecked()

        keep_path = self._pair.folder_a.path if keep_a else self._pair.folder_b.path
        trash_path = self._pair.folder_b.path if keep_a else self._pair.folder_a.path
        unique_in_trash = self._pair.only_in_b if keep_a else self._pair.only_in_a

        merge_note = ""
        if merge and unique_in_trash:
            merge_note = (
                f"\n\n{len(unique_in_trash)} unique file(s) will be copied "
                "into the kept folder first."
            )

        box = QMessageBox(self)
        box.setWindowTitle("Confirm")
        box.setText(
            f"<b>Keep:</b><br>&nbsp;&nbsp;{keep_path}<br><br>"
            f"<b>Move to trash:</b><br>&nbsp;&nbsp;{trash_path}"
            f"{merge_note}<br><br>"
            "This action can be undone from the <b>Trash</b> tab."
        )
        box.setStandardButtons(
            QMessageBox.StandardButton.Ok | QMessageBox.StandardButton.Cancel
        )
        box.setDefaultButton(QMessageBox.StandardButton.Cancel)
        if box.exec() != QMessageBox.StandardButton.Ok:
            return

        try:
            if merge and unique_in_trash:
                for record in unique_in_trash:
                    src = trash_path / Path(record.rel_path)
                    dst = keep_path / Path(record.rel_path)
                    if src.exists() and not dst.exists():
                        dst.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(src, dst)

            self._trash.move_to_trash(trash_path)
            self.trashed_path = trash_path
            self.accept()

        except Exception as exc:
            QMessageBox.critical(
                self,
                "Error",
                f"Failed to apply action:\n\n{exc}",
            )
