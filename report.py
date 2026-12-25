"""Summarise a recorded run: python report.py [logs/..._readings.csv]"""

import csv
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

COLUMNS = [
    ("temperature_c", "Temperature, °C"),
    ("supply_v", "Supply, V"),
    ("fan_rpm", "Fan, rpm"),
    ("signal_dbm", "Signal, dBm"),
]
GAP_S = 1.0  # readings should be 0.2 seconds apart


def summarise(readings_path: Path) -> str:
    events_path = readings_path.with_name(readings_path.name.replace("_readings", "_events"))
    with readings_path.open(encoding="utf-8-sig", newline="") as file:
        # A crash can leave the last line half written.
        rows = [row for row in csv.DictReader(file) if row.get("signal_dbm")]
    if not rows:
        return f"{readings_path.name}: no readings were recorded"

    times = [datetime.fromisoformat(row["time"]) for row in rows]
    gaps = [(b - a).total_seconds() for a, b in zip(times, times[1:])]
    long_gaps = [gap for gap in gaps if gap > GAP_S]
    lines = [
        readings_path.name,
        f"{len(rows)} readings over {(times[-1] - times[0]).total_seconds():.0f} seconds",
        f"{len(long_gaps)} gaps longer than {GAP_S:.0f} second"
        + (f", the longest {max(long_gaps):.1f} seconds" if long_gaps else ""),
        "",
        f"{'':<18}{'lowest':>9}{'average':>9}{'highest':>9}",
    ]
    for column, title in COLUMNS:
        values = [float(row[column]) for row in rows]
        average = sum(values) / len(values)
        lines.append(f"{title:<18}{min(values):>9.1f}{average:>9.1f}{max(values):>9.1f}")

    if events_path.exists():
        with events_path.open(encoding="utf-8-sig", newline="") as file:
            events = [row for row in csv.DictReader(file) if row.get("event")]
        counts = Counter(row["level"] for row in events)
        lines += ["", "Events: " + ", ".join(f"{n} {level}" for level, n in counts.most_common())]
        lines += [f"  {e['time'][11:19]}  {e['event']}" for e in events if e["level"] == "FAULT"]
    return "\n".join(lines)


def main() -> int:
    if len(sys.argv) > 1:
        path = Path(sys.argv[1])
    else:
        recorded = sorted((Path(__file__).parent / "logs").glob("*_readings.csv"))
        if not recorded:
            print("Nothing recorded yet. Run run.py first.")
            return 1
        path = recorded[-1]
    sys.stdout.reconfigure(encoding="utf-8")
    print(summarise(path))
    return 0


if __name__ == "__main__":
    sys.exit(main())
