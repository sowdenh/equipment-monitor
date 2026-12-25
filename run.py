"""Start the simulated equipment and the monitor together."""

import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def main() -> int:
    equipment = subprocess.Popen(
        [sys.executable, "-m", "equipment"], cwd=HERE, stdout=subprocess.PIPE, text=True
    )
    try:
        line = equipment.stdout.readline().split()
        if len(line) != 2 or line[0] != "PORT":
            print("The simulated equipment did not start. Its error is above.")
            return 1
        print(f"Equipment is on port {line[1]}. Close the monitor window to stop both.")
        return subprocess.call([sys.executable, "-m", "monitor", "--port", line[1]], cwd=HERE)
    except KeyboardInterrupt:
        return 0
    finally:
        equipment.terminate()
        equipment.wait()


if __name__ == "__main__":
    sys.exit(main())
