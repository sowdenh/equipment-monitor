"""How the sensor unit behaves: heat, fan, power and signal.

All figures are made up. There is no networking or window here.
"""

import random
from dataclasses import dataclass

import protocol
from protocol import Command, CommandRequest, Reply, Result, Telemetry

FULL_SPEED_RPM = 5000
NORMAL_FAN_POWER = 60


@dataclass
class Faults:
    """Things that can be broken on purpose."""

    fan_failed: bool = False
    airflow_blocked: bool = False
    supply_low: bool = False
    antenna_loose: bool = False
    frozen: bool = False  # keeps sending, but the readings never change
    silent: bool = False  # stays connected, but sends no readings
    damage_messages: bool = False
    lose_messages: bool = False


class SensorUnit:
    def __init__(self, seed: int | None = None) -> None:
        self.faults = Faults()
        self._random = random.Random(seed)
        self.restart()

    def restart(self) -> None:
        """Start again from normal readings. Broken parts stay broken."""
        self._uptime_s = 0.0
        self.fan_power = NORMAL_FAN_POWER
        self._fan_rpm = self.fan_power / 100 * FULL_SPEED_RPM
        self._temperature = 50.0
        self._supply = 24.0
        self._signal = -60.0
        self.reading = self._measure()

    def step(self, seconds: float) -> None:
        if self.faults.frozen:
            return
        self._uptime_s += seconds
        faults = self.faults
        supply = 18.8 if faults.supply_low else 24.0
        self._supply = _approach(self._supply, supply, seconds, 0.5)
        # A fan on low voltage turns more slowly.
        rpm = self.fan_power / 100 * FULL_SPEED_RPM * self._supply / 24
        self._fan_rpm = _approach(self._fan_rpm, 0 if faults.fan_failed else rpm, seconds, 1)
        cooling = self._fan_rpm / FULL_SPEED_RPM * (0.3 if faults.airflow_blocked else 1)
        self._temperature = _approach(self._temperature, 80 - 50 * cooling, seconds, 4)
        self._signal = _approach(self._signal, -97 if faults.antenna_loose else -60, seconds, 0.5)
        self.reading = self._measure()

    def _measure(self) -> Telemetry:
        noise = self._random.gauss
        return Telemetry(
            uptime_ms=round(self._uptime_s * 1000) & 0xFFFFFFFF,
            temperature_c=round(self._temperature + noise(0, 0.15), 1),
            supply_v=round(self._supply + noise(0, 0.02), 3),
            fan_rpm=max(0, round(self._fan_rpm + noise(0, 8))),
            fan_power=self.fan_power,
            signal_dbm=round(self._signal + noise(0, 0.4), 1),
        )

    def handle(self, request: CommandRequest, sequence: int) -> Reply:
        """Carry out a command that concerns the unit itself."""
        result, failed_parts = Result.OK, 0
        if request.command == Command.SELF_TEST:
            failed_parts = self._self_test()
        elif request.command == Command.SET_FAN:
            if request.value > 100:
                result = Result.BAD_VALUE
            else:
                self.fan_power = request.value
        else:
            result = Result.UNKNOWN_COMMAND
        return Reply(sequence, request.command, result, failed_parts)

    def _self_test(self) -> int:
        """Blocked airflow is not found: the unit has no sensor for it."""
        failed = 0
        if self.faults.fan_failed:
            failed |= protocol.FAN_FAILED
        if self.faults.supply_low:
            failed |= protocol.SUPPLY_FAILED
        if self.faults.antenna_loose:
            failed |= protocol.RECEIVER_FAILED
        return failed


def _approach(value: float, target: float, seconds: float, time_constant: float) -> float:
    """Move part of the way to the target, as heating and cooling do."""
    return value + (target - value) * min(1, seconds / time_constant)
