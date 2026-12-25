from dataclasses import replace

import pytest

from monitor.health import Check, Health, Level, Status
from protocol import Telemetry

NORMAL = Telemetry(0, 50.0, 24.0, 3000, 60, -60.0)


class Feed:
    """Sends readings to Health five times a second, on a made-up clock."""

    def __init__(self):
        self.health, self.now, self.sequence, self.events = Health(), 0.0, 0, []

    def send(self, count=1, **changes):
        for _ in range(count):
            self.now += 0.2
            self.sequence += 1
            uptime = round(self.now * 1000)
            reading = replace(NORMAL, **{"uptime_ms": uptime, **changes})
            self.events += self.health.on_telemetry(self.sequence & 0xFFFF, reading, self.now)
        return self.health

    @property
    def texts(self):
        return [event.text for event in self.events]


@pytest.fixture
def feed():
    feed = Feed()
    feed.send(50)
    feed.events.clear()
    return feed


def causes(health):
    return [d.cause for d in health.diagnose()]


def test_normal_readings_are_good(feed):
    assert feed.health.status == Status.GOOD
    assert causes(feed.health) == []


def test_nothing_received_is_unknown_not_good():
    assert Health().status == Status.NO_DATA


@pytest.mark.parametrize(
    "changes, status",
    [
        ({"temperature_c": 59.9}, Status.GOOD),
        ({"temperature_c": 60.0}, Status.WARNING),
        ({"temperature_c": 75.0}, Status.FAULT),
        ({"supply_v": 22.1}, Status.GOOD),
        ({"supply_v": 22.0}, Status.WARNING),
        ({"supply_v": 20.0}, Status.FAULT),
        ({"signal_dbm": -84.9}, Status.GOOD),
        ({"signal_dbm": -85.0}, Status.WARNING),
        ({"signal_dbm": -105.0}, Status.FAULT),
        ({"fan_rpm": 1801}, Status.GOOD),
        ({"fan_rpm": 1800}, Status.WARNING),
        ({"fan_rpm": 600}, Status.FAULT),
    ],
)
def test_each_limit(feed, changes, status):
    assert feed.send(3, **changes).status == status


def test_one_or_two_odd_readings_raise_no_alarm(feed):
    feed.send(2, temperature_c=90)
    feed.send(3)
    assert feed.events == []


def test_hovering_at_the_limit_raises_one_alarm():
    check, changes = Check("Temperature", 60, 75, 3), 0
    for value in [60.2, 60.1, 60.3] + [59.8, 59.9, 59.7, 60.1, 60.2, 60.3] * 20:
        changes += check.update(value)
    assert changes == 1 and check.level == Level.WARNING
    assert [check.update(56.9) for _ in range(3)] == [False, False, True]


def test_fan_gets_time_to_reach_a_new_speed(feed):
    feed.send(20, fan_power=100, fan_rpm=1500)  # 4 seconds
    assert feed.events == []
    feed.send(10, fan_power=100, fan_rpm=1500)
    assert causes(feed.health) == ["The fan is not reaching its set speed"]


def test_fan_told_to_stop_is_not_a_fault(feed):
    feed.send(40, fan_power=0, fan_rpm=0)
    assert feed.health.fan.level == Level.GOOD


def test_silence_becomes_unknown_and_recovers(feed):
    assert feed.health.tick(feed.now + 1.9) == []
    events = feed.health.tick(feed.now + 2.0)
    assert [e.text for e in events] == ["No readings are arriving"]
    assert feed.health.status == Status.NO_DATA
    feed.now += 60
    assert feed.send().status == Status.GOOD


def test_frozen_readings_are_not_called_good(feed):
    feed.send(15, uptime_ms=round(feed.now * 1000))
    assert feed.health.status == Status.NO_DATA
    assert causes(feed.health) == ["The unit is sending the same reading again and again"]
    feed.send()
    assert feed.health.status == Status.GOOD


def test_low_supply_and_slow_fan_list_the_supply_first(feed):
    feed.send(5, supply_v=19, fan_rpm=500, temperature_c=80)
    assert causes(feed.health) == [
        "Power supply voltage is low",
        "The fan is not reaching its set speed",
    ]


def test_hot_with_a_working_fan_points_at_airflow(feed):
    feed.send(5, temperature_c=70)
    assert causes(feed.health) == ["The unit is hot although the fan is turning"]


def test_missing_and_damaged_messages_are_told_apart(feed):
    damaged = Feed()
    for target in (feed, damaged):
        for _ in range(20):
            target.sequence += 1  # this one never arrives intact
            if target is damaged:
                target.health.on_damaged(target.now)
            target.send(2)
    assert causes(feed.health) == ["Messages go missing on the way"]
    assert causes(damaged.health) == ["Messages arrive damaged"]
    assert feed.health.lost == 20
    feed.send(60)
    assert feed.health.status == Status.GOOD


def test_late_and_repeated_messages_are_ignored(feed):
    before = feed.health.latest
    for sequence in (feed.sequence, feed.sequence - 3):
        feed.health.on_telemetry(sequence, replace(NORMAL, temperature_c=99), feed.now)
    assert feed.health.latest is before and feed.health.lost == 0


def test_sequence_number_wraps_without_a_false_loss():
    feed = Feed()
    feed.sequence = 65530
    assert feed.send(20).lost == 0
    assert feed.health.received == 20
