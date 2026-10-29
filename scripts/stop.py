"""Stop a background Splash instance started with scripts/start.py --background."""
import argparse
import os
from pathlib import Path
import signal
import subprocess
import sys
import time


def _is_splash_process(pid, port):
    try:
        os.kill(pid, 0)
    except (ProcessLookupError, PermissionError):
        return False
    try:
        cmdline = Path(f"/proc/{pid}/cmdline").read_bytes().replace(b"\0", b" ").decode()
    except OSError:
        try:
            cmdline = subprocess.check_output(["ps", "-p", str(pid), "-o", "command="], text=True).strip()
        except (OSError, subprocess.SubprocessError):
            return False
    return "uvicorn" in cmdline and "backend.app:app" in cmdline and f"--port {port}" in cmdline


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    pid_file = root / ".local-data" / "runtime" / f"splash-{args.port}.pid"
    if not pid_file.exists():
        print(f"No background Splash instance recorded for port {args.port}.")
        return 0
    try:
        pid = int(pid_file.read_text().strip())
    except (ValueError, OSError):
        pid_file.unlink(missing_ok=True)
        print("Removed an invalid Splash PID file.")
        return 0

    if not _is_splash_process(pid, args.port):
        pid_file.unlink(missing_ok=True)
        print("Removed a stale Splash PID file; no matching server process was found.")
        return 0

    try:
        if sys.platform == "win32":
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], check=False,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        else:
            os.kill(pid, signal.SIGTERM)
    except ProcessLookupError:
        pass
    except PermissionError:
        print(f"Cannot stop Splash process {pid}: permission denied.", file=sys.stderr)
        return 1

    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        try:
            os.kill(pid, 0)
        except (ProcessLookupError, PermissionError):
            break
        time.sleep(0.2)
    else:
        if sys.platform != "win32":
            os.kill(pid, signal.SIGKILL)
    pid_file.unlink(missing_ok=True)
    print(f"Stopped Splash on port {args.port}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
