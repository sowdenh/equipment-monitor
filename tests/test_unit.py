import pytest

import protocol
from equipment.unit import SensorUnit
from protocol import Command, CommandRequest, Result


def run(unit, seconds):
    for _ in range(round(seconds / 0.2)):
        unit.step(0.2)
    return unit.reading


def test_stays_normal_when_nothing_is_broken():
    reading = run(SensorUnit(seed=1), 600)
    assert 48 < reading.temperature_c < 52 and 23.8 < reading.supply_v < 24.2


def test_overheats_without_a_fan():
    unit = SensorUnit(seed=1)
    unit.faults.fan_failed = True
    assert run(unit, 60).temperature_c > 75


@pytest.mark.parametrize(
    "value, result, power",
    [(0, Result.OK, 0), (100, Result.OK, 100), (101, Result.BAD_VALUE, 60)],
)
def test_fan_power_limits(value, result, power):
    unit = SensorUnit()
    assert unit.handle(CommandRequest(Command.SET_FAN, value), 9).result == result
    assert unit.fan_power == power


def test_unknown_command_is_refused():
    assert SensorUnit().handle(CommandRequest(77), 9).result == Result.UNKNOWN_COMMAND


def test_self_test_names_the_broken_parts():
    unit = SensorUnit()
    unit.faults.fan_failed = unit.faults.antenna_loose = True
    reply = unit.handle(CommandRequest(Command.SELF_TEST), 9)
    assert reply.failed_parts == protocol.FAN_FAILED | protocol.RECEIVER_FAILED


def test_every_reading_fits_the_message():
    unit = SensorUnit(seed=2)
    unit.faults.supply_low = unit.faults.antenna_loose = unit.faults.fan_failed = True
    for _ in range(500):
        unit.step(0.2)
        assert protocol.Telemetry.unpack(unit.reading.pack()) == unit.reading
