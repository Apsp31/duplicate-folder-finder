from pathlib import Path

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from core.comparator import find_duplicates
from core.hasher import FileHasher
from core.scanner import FolderScanner


class _ScanWorker(QThread):
    progress_update = Signal(str, int, int)
    scan_finished = Signal(list)
    scan_error = Signal(str)

    def __init__(
        self,
        root: str,
        threshold: float,
        min_files: int,
        num_workers: int,
    ):
        super().__init__()
        self._root = Path(root)
        self._threshold = threshold
        self._min_files = min_files
        self._num_workers = num_workers
        self._scanner: FolderScanner | None = None

    def run(self) -> None:
        try:
            hasher = FileHasher()
            self._scanner = FolderScanner(hasher)

            fingerprints = self._scanner.scan(
                self._root,
                progress_cb=lambda s, c, t: self.progress_update.emit(s, c, t),
                min_files=self._min_files,
                num_workers=self._num_workers,
            )

            groups = find_duplicates(
                fingerprints,
                threshold=self._threshold,
                progress_cb=lambda s, c, t: self.progress_update.emit(s, c, t),
            )

            self.scan_finished.emit(groups)
        except Exception:
            import traceback
            self.scan_error.emit(traceback.format_exc())

    def cancel(self) -> None:
        if self._scanner:
            self._scanner.cancel()


class ScanPage(QWidget):
    scan_completed = Signal(list)

    def __init__(self):
        super().__init__()
        self._worker: _ScanWorker | None = None
        self._build_ui()

    def _build_ui(self) -> None:
        root_layout = QVBoxLayout(self)
        root_layout.setSpacing(14)

        # ── Directory picker ──────────────────────────────────────────────────
        dir_box = QGroupBox("Directory to scan")
        dir_row = QHBoxLayout(dir_box)
        self._dir_edit = QLineEdit()
        self._dir_edit.setPlaceholderText("Select or type a folder path…")
        browse_btn = QPushButton("Browse…")
        browse_btn.clicked.connect(self._browse)
        dir_row.addWidget(self._dir_edit)
        dir_row.addWidget(browse_btn)
        root_layout.addWidget(dir_box)

        # ── Settings ─────────────────────────────────────────────────────────
        settings_box = QGroupBox("Settings")
        form = QFormLayout(settings_box)

        threshold_row = QHBoxLayout()
        self._threshold_slider = QSlider(Qt.Orientation.Horizontal)
        self._threshold_slider.setRange(50, 100)
        self._threshold_slider.setValue(85)
        self._threshold_lbl = QLabel("85%")
        self._threshold_slider.valueChanged.connect(
            lambda v: self._threshold_lbl.setText(f"{v}%")
        )
        threshold_row.addWidget(self._threshold_slider)
        threshold_row.addWidget(self._threshold_lbl)
        form.addRow("Similarity threshold:", threshold_row)

        self._min_files_spin = QSpinBox()
        self._min_files_spin.setRange(1, 10000)
        self._min_files_spin.setValue(2)
        form.addRow("Minimum files per folder:", self._min_files_spin)

        self._workers_spin = QSpinBox()
        self._workers_spin.setRange(1, 32)
        self._workers_spin.setValue(4)
        self._workers_spin.setToolTip(
            "Parallel hash threads.\n"
            "Use 1 for spinning/mechanical disks.\n"
            "Use 4–8 for SSDs."
        )
        form.addRow("Hash worker threads:", self._workers_spin)
        root_layout.addWidget(settings_box)

        # ── Buttons ───────────────────────────────────────────────────────────
        btn_row = QHBoxLayout()
        self._scan_btn = QPushButton("Start Scan")
        self._scan_btn.setMinimumHeight(36)
        self._scan_btn.clicked.connect(self._start)
        self._cancel_btn = QPushButton("Cancel")
        self._cancel_btn.setMinimumHeight(36)
        self._cancel_btn.setEnabled(False)
        self._cancel_btn.clicked.connect(self._cancel)
        btn_row.addWidget(self._scan_btn)
        btn_row.addWidget(self._cancel_btn)
        root_layout.addLayout(btn_row)

        # ── Progress ──────────────────────────────────────────────────────────
        self._progress = QProgressBar()
        self._progress.setTextVisible(True)
        root_layout.addWidget(self._progress)

        self._status_lbl = QLabel("Ready.")
        self._status_lbl.setWordWrap(True)
        root_layout.addWidget(self._status_lbl)

        root_layout.addStretch()

    # ── Slots ─────────────────────────────────────────────────────────────────

    def _browse(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Select folder to scan")
        if d:
            self._dir_edit.setText(d)

    def _start(self) -> None:
        root = self._dir_edit.text().strip()
        if not root or not Path(root).is_dir():
            self._status_lbl.setText("Please select a valid directory first.")
            return

        self._scan_btn.setEnabled(False)
        self._cancel_btn.setEnabled(True)
        self._progress.setRange(0, 0)
        self._status_lbl.setText("Starting…")

        self._worker = _ScanWorker(
            root=root,
            threshold=self._threshold_slider.value() / 100.0,
            min_files=self._min_files_spin.value(),
            num_workers=self._workers_spin.value(),
        )
        self._worker.progress_update.connect(self._on_progress)
        self._worker.scan_finished.connect(self._on_finished)
        self._worker.scan_error.connect(self._on_error)
        self._worker.start()

    def _cancel(self) -> None:
        if self._worker:
            self._worker.cancel()
        self._cancel_btn.setEnabled(False)
        self._status_lbl.setText("Cancelling…")

    def _on_progress(self, status: str, current: int, total: int) -> None:
        self._status_lbl.setText(status)
        if total > 0:
            self._progress.setRange(0, total)
            self._progress.setValue(current)
        else:
            self._progress.setRange(0, 0)

    def _on_finished(self, groups: list) -> None:
        self._scan_btn.setEnabled(True)
        self._cancel_btn.setEnabled(False)
        self._progress.setRange(0, 100)
        self._progress.setValue(100)
        self._status_lbl.setText(
            f"Done. Found {len(groups)} duplicate group(s). "
            "Switch to the Results tab."
        )
        self.scan_completed.emit(groups)

    def _on_error(self, tb: str) -> None:
        self._scan_btn.setEnabled(True)
        self._cancel_btn.setEnabled(False)
        self._progress.setRange(0, 100)
        self._progress.setValue(0)
        self._status_lbl.setText(f"Error during scan:\n{tb[:400]}")
