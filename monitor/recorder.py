"""Saves events and readings as CSV files, which report.py and Excel can open."""

import csv
from datetime import datetime
from pathlib import Path

from monitor.health import Event
from protocol import Telemetry

READING_COLUMNS = [
    "time", "uptime_s", "temperature_c", "supply_v", "fan_rpm", "fan_power", "signal_dbm",
]  # fmt: skip


class Recorder:
    def __init__(self, folder: Path) -> None:
        folder.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S-%f")
        self.events_path = folder / f"{stamp}_events.csv"
        self.readings_path = folder / f"{stamp}_readings.csv"
        # utf-8-sig lets Excel show the degree sign correctly.
        self._events_file = self.events_path.open("w", newline="", encoding="utf-8-sig")
        self._readings_file = self.readings_path.open("w", newline="", encoding="utf-8-sig")
        self._events = csv.writer(self._events_file)
        self._readings = csv.writer(self._readings_file)
        self._events.writerow(["time", "level", "event"])
        self._readings.writerow(READING_COLUMNS)

    def event(self, time: datetime, event: Event) -> None:
        self._events.writerow([time.isoformat(timespec="milliseconds"), event.level.name, event.text])
        # Events are rare and matter most after a crash, so save each at once.
        self._events_file.flush()

    def reading(self, time: datetime, reading: Telemetry) -> None:
        self._readings.writerow(
            [
                time.isoformat(timespec="milliseconds"),
                reading.uptime_ms / 1000,
                reading.temperature_c,
                reading.supply_v,
                reading.fan_rpm,
                reading.fan_power,
                reading.signal_dbm,
            ]
        )

    def close(self) -> None:
        self._events_file.close()
        self._readings_file.close()
