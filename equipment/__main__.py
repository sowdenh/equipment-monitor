"""Start the simulated equipment: python -m equipment --port 5600"""

import argparse
import sys

from PySide6.QtWidgets import QApplication

from equipment.server import EquipmentServer
from equipment.unit import SensorUnit
from equipment.window import FaultWindow


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the simulated equipment.")
    parser.add_argument("--port", type=int, default=0, help="0 lets the system pick a free port")
    options = parser.parse_args()

    app = QApplication(sys.argv[:1])
    app.setStyle("Fusion")
    unit = SensorUnit()
    server = EquipmentServer(unit, options.port)
    window = FaultWindow(unit, server.port)
    server.restarted.connect(window.show_faults)
    window.show()
    print(f"PORT {server.port}", flush=True)  # run.py reads this line
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
