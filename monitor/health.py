"""Decides whether the equipment is healthy, and what is probably wrong.

No sockets, windows or clocks here. The caller passes the time in, so a test
can cover ten minutes in a millisecond.
"""

from collections import deque
from dataclasses import dataclass
from enum import IntEnum

from protocol import Telemetry

NO_DATA_AFTER_S = 2.0
FROZEN_AFTER_S = 2.0
FAN_SETTLE_S = 5.0  # time a fan gets to reach a new speed
LINK_WINDOW_S = 10.0
LINK_WARN_SHARE = 0.10
READINGS_TO_CONFIRM = 3  # one odd reading must not raise an alarm
FULL_SPEED_RPM = 5000


class Level(IntEnum):
    GOOD = 0
    WARNING = 1
    FAULT = 2


class Status(IntEnum):
    GOOD = 0
    WARNING = 1
    FAULT = 2
    NO_DATA = 3


@dataclass(frozen=True)
class Event:
    level: Status
    text: str


@dataclass(frozen=True)
class Diagnosis:
    cause: str
    next_step: str


class Check:
    """Compares one reading with its limits.

    Two rules stop an alarm flickering when a reading hovers at a limit. A
    change must last for three readings, and to clear, the reading must come
    back past the limit by a margin.
    """

    def __init__(self, name: str, warn: float, fault: float, margin: float) -> None:
        self.name = name
        # If the fault limit is below the warning limit, low readings are bad.
        self._sign = 1 if fault > warn else -1
        self._limits = {Level.WARNING: warn * self._sign, Level.FAULT: fault * self._sign}
        self._margin = margin
        self.level = Level.GOOD
        self._candidate = Level.GOOD
        self._count = 0

    def update(self, value: float) -> bool:
        """Take a reading. Return True if the level changed."""
        value *= self._sign
        new = Level.GOOD
        for level, limit in self._limits.items():
            if self.level >= level:
                limit -= self._margin
            if value >= limit:
                new = level
        if new == self.level:
            self._count = 0
            return False
        self._count = self._count + 1 if new == self._candidate else 1
        self._candidate = new
        if self._count < READINGS_TO_CONFIRM:
            return False
        self.level, self._count = new, 0
        return True


class Health:
    def __init__(self) -> None:
        self.start_session(0.0)

    def start_session(self, now: float) -> None:
        """Forget everything. Called for each new connection."""
        self.temperature = Check("Temperature", 60, 75, 3)
        self.supply = Check("Supply voltage", 22, 20, 0.5)
        self.fan = Check("Fan speed", 0.6, 0.2, 0.1)
        self.signal = Check("Signal", -85, -105, 3)
        self.latest: Telemetry | None = None
        self.received = 0
        self.lost = 0
        self.damaged = 0
        self.link_poor = False
        self.frozen = False
        self.no_data = True
        self._waiting_since = now
        self._last_time: float | None = None
        self._last_sequence: int | None = None
        self._uptime_changed_at = now
        self._fan_changed_at = now
        self._window: deque[tuple[float, int, int, int]] = deque()

    @property
    def checks(self) -> tuple[Check, ...]:
        return (self.temperature, self.supply, self.fan, self.signal)

    @property
    def status(self) -> Status:
        if self.no_data or self.frozen:
            return Status.NO_DATA
        worst = max(check.level for check in self.checks)
        if worst == Level.GOOD and self.link_poor:
            return Status.WARNING
        return Status(worst)

    def on_telemetry(self, sequence: int, reading: Telemetry, now: float) -> list[Event]:
        if self._last_sequence is None:
            missing = 0
        else:
            step = (sequence - self._last_sequence) & 0xFFFF
            if step == 0 or step >= 0x8000:
                return []  # a repeat, or older than what is on screen
            missing = step - 1
        self._last_sequence = sequence
        self.received += 1
        self.lost += missing
        self._window.append((now, 1, missing, 0))

        events = []
        if self.no_data:
            self.no_data = False
            self._uptime_changed_at = now
            events.append(Event(Status.GOOD, "Receiving readings"))
        previous, self.latest = self.latest, reading
        self._last_time = now
        if previous is None or reading.uptime_ms != previous.uptime_ms:
            self._uptime_changed_at = now
            if self.frozen:
                self.frozen = False
                events.append(Event(Status.GOOD, "Readings are changing again"))
        if previous is None or reading.fan_power != previous.fan_power:
            self._fan_changed_at = now
        if now - self._uptime_changed_at < FROZEN_AFTER_S:
            events += self._run_checks(reading, now)
        return events + self.tick(now)

    def _run_checks(self, reading: Telemetry, now: float) -> list[Event]:
        values = [
            (self.temperature, reading.temperature_c, f"{reading.temperature_c:.1f} °C"),
            (self.supply, reading.supply_v, f"{reading.supply_v:.1f} V"),
            (self.signal, reading.signal_dbm, f"{reading.signal_dbm:.0f} dBm"),
        ]
        expected = reading.fan_power / 100 * FULL_SPEED_RPM
        # A slow fan is only a problem if it was told to run, and has had time.
        if now - self._fan_changed_at >= FAN_SETTLE_S:
            share = reading.fan_rpm / expected if expected >= 500 else 1.0
            values.append((self.fan, share, f"{reading.fan_rpm} rpm, {expected:.0f} expected"))
        words = {Level.GOOD: "back to normal", Level.WARNING: "warning", Level.FAULT: "fault"}
        return [
            Event(Status(check.level), f"{check.name} {words[check.level]}: {shown}")
            for check, value, shown in values
            if check.update(value)
        ]

    def on_damaged(self, now: float) -> None:
        self.damaged += 1
        self._window.append((now, 0, 0, 1))

    def tick(self, now: float) -> list[Event]:
        """Notice things that happen when no message arrives."""
        events = []
        since = self._waiting_since if self._last_time is None else self._last_time
        if not self.no_data and now - since >= NO_DATA_AFTER_S:
            self.no_data = True
            self._last_sequence = None  # accept whatever number comes next
            events.append(Event(Status.NO_DATA, "No readings are arriving"))
        if (
            not self.no_data
            and not self.frozen
            and now - self._uptime_changed_at >= FROZEN_AFTER_S
        ):
            self.frozen = True
            events.append(Event(Status.NO_DATA, "Readings are frozen: the unit's clock has stopped"))
        events += self._check_link(now)
        return events

    def _check_link(self, now: float) -> list[Event]:
        while self._window and now - self._window[0][0] > LINK_WINDOW_S:
            self._window.popleft()
        good, missing, _ = self._window_totals()
        total = good + missing
        share = missing / total if total else 0.0
        # Wait for 10 messages, so that one early loss is not "50% lost".
        if not self.link_poor and total >= 10 and share >= LINK_WARN_SHARE:
            self.link_poor = True
            return [Event(Status.WARNING, f"Poor link: {share:.0%} of readings did not arrive intact")]
        if self.link_poor and not self.no_data and share < LINK_WARN_SHARE / 2:
            self.link_poor = False
            return [Event(Status.GOOD, "Link back to normal")]
        return []

    def _window_totals(self) -> tuple[int, int, int]:
        return tuple(sum(entry[i] for entry in self._window) for i in (1, 2, 3))

    def diagnose(self, connected: bool = True) -> list[Diagnosis]:
        """Name the likely causes, most basic first."""
        if not connected:
            return [
                Diagnosis(
                    "Can't connect to the equipment",
                    "Check that it is switched on and that the address is right.",
                )
            ]
        if self.no_data:
            return [
                Diagnosis(
                    "Connected, but no readings are arriving",
                    "Commands use TCP and readings use UDP. Check whether a firewall blocks "
                    "UDP, then restart the unit.",
                )
            ]
        if self.frozen:
            return [
                Diagnosis(
                    "The unit is sending the same reading again and again",
                    "Don't trust the values shown. Restart the unit.",
                )
            ]
        found = []
        if self.supply.level:
            found.append(
                Diagnosis(
                    "Power supply voltage is low",
                    "Measure the supply output. Fix this first, because low voltage also "
                    "slows the fan.",
                )
            )
        if self.fan.level:
            found.append(
                Diagnosis(
                    "The fan is not reaching its set speed",
                    "Run the self-test, then check the fan and its connector.",
                )
            )
        elif self.temperature.level:
            found.append(
                Diagnosis(
                    "The unit is hot although the fan is turning",
                    "Check for a blocked filter or vent, and that fan power is not set too low.",
                )
            )
        if self.signal.level:
            found.append(Diagnosis("The signal is weak", "Check the antenna and its cable."))
        if self.link_poor:
            _, missing, damaged = self._window_totals()
            if damaged >= missing / 2:
                found.append(
                    Diagnosis(
                        "Messages arrive damaged",
                        "Check the cable and connectors, and look for electrical interference.",
                    )
                )
            else:
                found.append(
                    Diagnosis(
                        "Messages go missing on the way",
                        "Check for an overloaded network or a loose network connection.",
                    )
                )
        return found
