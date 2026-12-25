"""Start the monitor: python -m monitor --port 5600"""

import argparse
import sys
from pathlib import Path

from PySide6.QtWidgets import QApplication

from monitor.controller import Controller
from monitor.link import Link
from monitor.recorder import Recorder
from monitor.window import MonitorWindow


def main() -> int:
    parser = argparse.ArgumentParser(description="Watch the equipment.")
    parser.add_argument("--host", default="127.0.0.1", help="IP address of the equipment")
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--logs", type=Path, default=Path("logs"))
    options = parser.parse_args()

    app = QApplication(sys.argv[:1])
    app.setStyle("Fusion")
    controller = Controller(Link(options.host, options.port), Recorder(options.logs))
    window = MonitorWindow(controller, f"{options.host}:{options.port}")
    window.show()
    controller.start()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
