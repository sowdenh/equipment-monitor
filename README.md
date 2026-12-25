# Equipment monitor

A desktop application that watches a piece of equipment over the network, shows
its state, and tells the operator what is probably wrong. Written in Python with
Qt (PySide6).

The equipment is a made-up sensor unit that comes with the project, in its own
window, so you can break it on purpose and watch the monitor react.

![The monitor after the fan stopped](docs/images/fault.png)

## Run it on Windows

Needs Python 3.10 to 3.15. In PowerShell, from this folder:

```
py -3.15 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python run.py
```

Two windows open. Tick a box in **Simulated equipment** and watch **Equipment
monitor**. Close the monitor window to stop both.

| Command | What it does |
| --- | --- |
| `.venv\Scripts\python demo.py` | Breaks eight things without opening windows and checks each conclusion, in under a minute |
| `.venv\Scripts\python report.py` | Summarises the newest recording in `logs\` |
| `.venv\Scripts\python -m pytest` | Runs the tests |

On Linux, use `python3` and `.venv/bin/python` instead.

## How it is arranged

| File | Job |
| --- | --- |
| `protocol.py` | Turns readings and commands into bytes and back |
| `equipment/unit.py` | How the made-up unit heats, cools and fails |
| `equipment/server.py` | Puts the unit on the network |
| `monitor/link.py` | Connects, reconnects, sends commands, receives readings |
| `monitor/health.py` | Decides the status and the likely cause |
| `monitor/recorder.py` | Saves readings and events as CSV |
| `monitor/controller.py` | Joins the three files above |
| `monitor/window.py` | Draws the screen |

[docs/message-format.md](docs/message-format.md) describes every byte sent, and
[docs/test-procedure.md](docs/test-procedure.md) is a hand test for the operator's
view.

## Limits

- The equipment is simulated. This has not been tried with real hardware.
- There is no login or encryption, and the simulator accepts connections from this
  computer only.
- The limits and advice are made up, not taken from a real device.
