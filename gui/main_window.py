from PySide6.QtWidgets import QMainWindow, QTabWidget, QStatusBar

from gui.scan_page import ScanPage
from gui.results_page import ResultsPage
from gui.trash_dialog import TrashPage


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Duplicate Folder Finder")

        self.tabs = QTabWidget()
        self.setCentralWidget(self.tabs)

        self.scan_page = ScanPage()
        self.results_page = ResultsPage()
        self.trash_page = TrashPage()

        self.tabs.addTab(self.scan_page, "Scan")
        self.tabs.addTab(self.results_page, "Results (0)")
        self.tabs.addTab(self.trash_page, "Trash")

        self._status = QStatusBar()
        self.setStatusBar(self._status)

        self.scan_page.scan_completed.connect(self._on_scan_done)
        self.results_page.trash_updated.connect(self.trash_page.refresh)

    def _on_scan_done(self, groups: list) -> None:
        self.results_page.set_groups(groups)
        self.tabs.setTabText(1, f"Results ({len(groups)})")
        self.tabs.setCurrentIndex(1)
        self._status.showMessage(
            f"Scan complete — {len(groups)} duplicate group(s) found."
        )
