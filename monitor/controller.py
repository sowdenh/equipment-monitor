"""Joins the connection, the health rules and the log. Knows nothing of windows."""

import time
from datetime import datetime

from PySide6.QtCore import QObject, QTimer, Signal

from monitor.health import Diagnosis, Event, Health, Status
from monitor.link import Link
from monitor.recorder import Recorder
from protocol import Command, Telemetry


class Controller(QObject):
    changed = Signal()  # something on screen may need redrawing
    reading = Signal(object)  # Telemetry
    session_started = Signal()
    logged = Signal(object, object)  # datetime, Event

    def __init__(self, link: Link, recorder: Recorder | None = None) -> None:
        super().__init__()
        self.link, self.recorder, self.health = link, recorder, Health()
        self.connected = False
        self._told_unreachable = False
        link.connected.connect(self._on_connected)
        link.disconnected.connect(self._on_disconnected)
        link.telemetry.connect(self._on_telemetry)
        link.damaged.connect(lambda: self.health.on_damaged(time.monotonic()))
        link.command_done.connect(self._on_command_done)
        self._timer = QTimer(self, interval=250)
        self._timer.timeout.connect(self._tick)

    def start(self) -> None:
        self._timer.start()
        self.link.start()

    def stop(self) -> None:
        self._timer.stop()
        self.link.stop()
        if self.recorder:
            self.recorder.close()
            self.recorder = None

    @property
    def status(self) -> Status:
        return self.health.status if self.connected else Status.NO_DATA

    @property
    def diagnosis(self) -> list[Diagnosis]:
        return self.health.diagnose(self.connected)

    def log(self, event: Event) -> None:
        now = datetime.now()
        if self.recorder:
            self.recorder.event(now, event)
        self.logged.emit(now, event)

    def _on_connected(self) -> None:
        self.connected, self._told_unreachable = True, False
        self.health.start_session(time.monotonic())
        self.log(Event(Status.GOOD, "Connected"))
        self.session_started.emit()
        self.changed.emit()

    def _on_disconnected(self, why: str) -> None:
        if self.connected:
            self.log(Event(Status.NO_DATA, f"Disconnected: {why}"))
        elif not self._told_unreachable:
            # Say it once, not on every retry.
            self.log(Event(Status.NO_DATA, f"Can't connect, still trying: {why}"))
        self.connected, self._told_unreachable = False, True
        self.changed.emit()

    def _on_telemetry(self, sequence: int, reading: Telemetry) -> None:
        received = self.health.received
        events = self.health.on_telemetry(sequence, reading, time.monotonic())
        if self.health.received != received:  # not a repeat or a late one
            if self.recorder:
                self.recorder.reading(datetime.now(), reading)
            self.reading.emit(reading)
        self._finish(events)

    def _on_command_done(self, command: int, worked: bool, text: str) -> None:
        if command == Command.START_TELEMETRY and worked:
            return
        problem = not worked or "found a problem" in text
        self.log(Event(Status.WARNING if problem else Status.GOOD, text))
        self.changed.emit()

    def _tick(self) -> None:
        if self.connected:
            self._finish(self.health.tick(time.monotonic()))

    def _finish(self, events: list[Event]) -> None:
        for event in events:
            self.log(event)
        self.changed.emit()
