"""Break the equipment in eight ways and print what the monitor concludes.

Opens no windows. Exits with an error if any conclusion is wrong.
"""

import sys

from PySide6.QtCore import QCoreApplication, QElapsedTimer, QEventLoop, QTimer

from equipment.server import EquipmentServer
from equipment.unit import SensorUnit
from monitor.controller import Controller
from monitor.health import Status
from monitor.link import Link

SCENARIOS = [
    ("supply_low", "Supply voltage drops", Status.FAULT, "Power supply voltage is low"),
    ("antenna_loose", "Antenna comes loose", Status.WARNING, "The signal is weak"),
    ("damage_messages", "Messages arrive damaged", Status.WARNING, "Messages arrive damaged"),
    ("lose_messages", "Messages go missing", Status.WARNING, "Messages go missing on the way"),
    ("silent", "Readings stop", Status.NO_DATA, "Connected, but no readings are arriving"),
    ("frozen", "Readings freeze", Status.NO_DATA, "The unit is sending the same reading again and again"),
    ("airflow_blocked", "Airflow is blocked", Status.WARNING, "The unit is hot although the fan is turning"),
    ("fan_failed", "Fan stops", Status.FAULT, "The fan is not reaching its set speed"),
]  # fmt: skip


def wait_until(condition, seconds: float) -> float | None:
    """Run Qt until the condition holds. Return the seconds taken, or None."""
    clock = QElapsedTimer()
    clock.start()
    wake = QTimer(interval=50)  # so the loop below never sleeps for long
    wake.start()
    while not condition():
        if clock.elapsed() > seconds * 1000:
            return None
        QCoreApplication.processEvents(QEventLoop.ProcessEventsFlag.WaitForMoreEvents)
    return clock.elapsed() / 1000


def main() -> int:
    app = QCoreApplication.instance() or QCoreApplication(sys.argv[:1])  # noqa: F841
    unit = SensorUnit(seed=1)
    server = EquipmentServer(unit)
    monitor = Controller(Link("127.0.0.1", server.port))
    monitor.start()
    wrong = 0

    def healthy() -> bool:
        return monitor.status == Status.GOOD

    def concluded(status: Status, cause: str) -> bool:
        return monitor.status == status and [d.cause for d in monitor.diagnosis] == [cause]

    try:
        if wait_until(healthy, 5) is None:
            print("The monitor never connected.")
            return 1
        print(f"{'What broke':<26}{'Status':<10}{'Noticed in':<12}Monitor's conclusion")
        for fault, title, status, cause in SCENARIOS:
            setattr(unit.faults, fault, True)
            took = wait_until(lambda s=status, c=cause: concluded(s, c), 20)
            if took is None:
                wrong += 1
                print(f"{title:<26}WRONG: {monitor.status.name}, {monitor.diagnosis}")
            else:
                word = "UNKNOWN" if status == Status.NO_DATA else status.name
                print(f"{title:<26}{word:<10}{took:>5.1f} s     {cause}")
            setattr(unit.faults, fault, False)
            if wait_until(healthy, 30) is None:
                wrong += 1
                print("  It did not return to good after the repair.")
    finally:
        monitor.stop()
        server.close()
    print("Every conclusion was right." if not wrong else f"{wrong} checks failed.")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
