import sys
from PySide6.QtWidgets import QApplication
from gui.main_window import MainWindow


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("Duplicate Folder Finder")
    app.setStyle("Fusion")
    window = MainWindow()
    window.resize(1200, 750)
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
