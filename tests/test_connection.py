"""The monitor and the equipment talking over real sockets on this computer."""

import pytest
from PySide6.QtNetwork import QHostAddress, QTcpServer, QUdpSocket

import protocol
from demo import wait_until
from equipment.server import EquipmentServer
from equipment.unit import SensorUnit
from monitor.controller import Controller
from monitor.health import Status
from monitor.link import Link
from monitor.recorder import Recorder
from protocol import Command
from report import summarise


@pytest.fixture
def monitor(equipment, tmp_path):
    controller = Controller(Link("127.0.0.1", equipment.port), Recorder(tmp_path))
    controller.events = []
    controller.logged.connect(lambda _, event: controller.events.append(event.text))
    controller.start()
    assert wait_until(lambda: controller.status == Status.GOOD, 5) is not None
    yield controller
    controller.stop()


def saw(monitor, text, seconds=5):
    return wait_until(lambda: any(text in event for event in monitor.events), seconds) is not None


def test_commands_are_answered(monitor, equipment):
    monitor.link.send(Command.SET_FAN, 85)
    assert saw(monitor, "Set fan power: done")
    assert equipment.unit.fan_power == 85
    monitor.link.send(Command.SET_FAN, 101)
    assert saw(monitor, "Set fan power: refused, the value is not allowed")
    equipment.unit.faults.supply_low = True
    monitor.link.send(Command.SELF_TEST)
    assert saw(monitor, "Self-test: found a problem: power supply")


def test_answers_do_not_look_like_lost_readings(monitor):
    for _ in range(10):
        monitor.link.send(Command.SELF_TEST)
    received = monitor.health.received
    assert wait_until(lambda: monitor.health.received >= received + 5, 5) is not None
    assert monitor.health.lost == 0


def test_restart_reconnects_and_clears_a_freeze(monitor, equipment):
    equipment.unit.faults.frozen = True
    assert saw(monitor, "Readings are frozen")
    monitor.link.send(Command.RESTART)
    assert saw(monitor, "Restart: done")
    assert saw(monitor, "Disconnected")
    assert wait_until(lambda: monitor.status == Status.GOOD, 5) is not None


def test_reconnects_when_the_equipment_comes_back(monitor, equipment):
    port = equipment.port
    equipment.close()
    assert saw(monitor, "Disconnected")
    assert monitor.status == Status.NO_DATA
    monitor.link.send(Command.SELF_TEST)
    assert "Self-test: not connected" in monitor.events
    replacement = EquipmentServer(SensorUnit(seed=2), port)
    assert wait_until(lambda: monitor.status == Status.GOOD, 10) is not None
    replacement.close()


def test_newest_monitor_takes_over(monitor, equipment):
    second = Controller(Link("127.0.0.1", equipment.port))
    second.start()
    assert wait_until(lambda: second.status == Status.GOOD, 5) is not None
    second.stop()


def test_rubbish_sent_to_the_readings_port_is_only_counted(monitor):
    sender = QUdpSocket()
    port = monitor.link._udp.localPort()
    for data in (b"hello", b"", b"EM" * 500):
        sender.writeDatagram(data, QHostAddress("127.0.0.1"), port)
    assert wait_until(lambda: monitor.health.damaged >= 3, 5) is not None
    assert monitor.status == Status.GOOD


def test_a_device_that_never_answers_is_reported(app):
    server = QTcpServer()
    server.listen(QHostAddress("127.0.0.1"), 0)
    monitor = Controller(Link("127.0.0.1", server.serverPort()))
    events = []
    monitor.logged.connect(lambda _, event: events.append(event.text))
    monitor.start()
    assert wait_until(lambda: "Start readings: no answer within 2 seconds" in events, 5) is not None
    assert monitor.status == Status.NO_DATA
    monitor.stop()


def test_a_late_answer_is_not_taken_for_a_newer_one(app):
    link, done = Link("127.0.0.1", 1), []
    link.command_done.connect(lambda *result: done.append(result))
    link._waiting = {6: (Command.SELF_TEST, 0)}
    link._on_reply(protocol.Reply(5, Command.SELF_TEST, 0))
    assert done == []
    link._on_reply(protocol.Reply(6, Command.SELF_TEST, 0))
    assert done == [(Command.SELF_TEST, True, "Self-test: no problems found")]


def test_the_recording_can_be_summarised(monitor):
    assert wait_until(lambda: monitor.health.received >= 10, 5) is not None
    path = monitor.recorder.readings_path
    monitor.stop()
    text = summarise(path)
    assert "readings over" in text and "Temperature, °C" in text and "GOOD" in text
