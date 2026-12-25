"""A window for breaking the equipment on purpose."""

from PySide6.QtWidgets import QCheckBox, QLabel, QVBoxLayout, QWidget

from equipment.unit import SensorUnit

FAULTS = {
    "Parts": [
        ("fan_failed", "Fan stops"),
        ("airflow_blocked", "Airflow is blocked"),
        ("supply_low", "Supply voltage drops"),
        ("antenna_loose", "Antenna comes loose"),
    ],
    "Messages": [
        ("damage_messages", "Some messages arrive damaged"),
        ("lose_messages", "Some messages go missing"),
        ("silent", "Readings stop, connection stays open"),
        ("frozen", "Readings freeze (a restart clears this)"),
    ],
}


class FaultWindow(QWidget):
    def __init__(self, unit: SensorUnit, port: int) -> None:
        super().__init__()
        self.unit = unit
        self.setWindowTitle("Simulated equipment")
        self.boxes: dict[str, QCheckBox] = {}
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(f"Running on port {port}. Tick a box to break something."))
        for group, faults in FAULTS.items():
            layout.addSpacing(8)
            layout.addWidget(QLabel(f"<b>{group}</b>"))
            for name, text in faults:
                box = QCheckBox(text)
                box.toggled.connect(lambda on, n=name: setattr(self.unit.faults, n, on))
                self.boxes[name] = box
                layout.addWidget(box)
        layout.addSpacing(8)
        layout.addWidget(QLabel("Close this window to switch the equipment off."))
        layout.addStretch()

    def show_faults(self) -> None:
        """Match the boxes to the unit, after a restart has cleared one."""
        for name, box in self.boxes.items():
            box.setChecked(getattr(self.unit.faults, name))
