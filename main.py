import os
import sys

from PySide6.QtWidgets import QApplication

from ui.shredder_widget import ShredderWidget


def main() -> None:
    app = QApplication(sys.argv)
    app.setStyle("Fusion")

    base_dir = os.path.dirname(os.path.abspath(__file__))
    optional_wav = os.path.join(base_dir, "assets", "shred.wav")
    custom_wav = optional_wav if os.path.isfile(optional_wav) else None

    win = ShredderWidget(custom_wav_path=custom_wav)
    app.aboutToQuit.connect(win.close)
    win.center_on_screen()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
