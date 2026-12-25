import pytest
from PySide6.QtWidgets import QMessageBox

from demo import wait_until
from equipment.window import FAULTS, FaultWindow
from monitor.controller import Controller
from monitor.health import Status
from monitor.link import Link
from monitor.window import MonitorWindow


@pytest.fixture
def window(equipment):
    controller = Controller(Link("127.0.0.1", equipment.port))
    window = MonitorWindow(controller, "test")
    window.show()
    controller.start()
    assert wait_until(lambda: controller.status == Status.GOOD, 5) is not None
    yield window
    window.close()


def test_shows_a_fault_and_what_to_do(window, equipment):
    assert "Good" in window.banner.text()
    equipment.unit.faults.supply_low = True
    assert wait_until(lambda: "Fault" in window.banner.text(), 5) is not None
    assert "Fault" in window.supply.state.text()
    assert "Measure the supply output" in window.diagnosis.text()
    assert "Supply voltage fault" in window.table.item(0, 2).text()


def test_old_readings_are_never_shown_as_live(window, equipment):
    equipment.close()
    assert wait_until(lambda: "Unknown" in window.banner.text(), 5) is not None
    assert all(tile.value.text().startswith("was ") for tile in window.tiles)
    assert all(tile.trend._values[-1] is None for tile in window.tiles)
    assert not any(button.isEnabled() for button in window.buttons)


def test_the_fan_button_sends_the_slider_value(window, equipment):
    window.fan_slider.setValue(90)
    window.set_fan.click()
    assert wait_until(lambda: equipment.unit.fan_power == 90, 5) is not None


@pytest.mark.parametrize("answer, restarts", [("No", 0), ("Yes", 1)])
def test_restart_asks_first(window, equipment, monkeypatch, answer, restarts):
    count = []
    equipment.restarted.connect(lambda: count.append(1))
    button = getattr(QMessageBox.StandardButton, answer)
    monkeypatch.setattr(QMessageBox, "question", lambda *_: button)
    window.restart.click()
    wait_until(lambda: count, 1)
    assert len(count) == restarts


def test_every_fault_has_a_working_box(equipment):
    window = FaultWindow(equipment.unit, equipment.port)
    names = {name for group in FAULTS.values() for name, _ in group}
    assert names == set(vars(equipment.unit.faults))
    for name in names:
        window.boxes[name].click()
        assert getattr(equipment.unit.faults, name) is True
    equipment.unit.faults.frozen = False
    window.show_faults()
    assert not window.boxes["frozen"].isChecked()
