"""Start Splash from its virtual environment on loopback only."""
import argparse
import os
from pathlib import Path
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request


def _runtime_paths(root, port):
    runtime = root / ".local-data" / "runtime"
    runtime.mkdir(parents=True, exist_ok=True)
    return runtime / f"splash-{port}.pid", runtime / f"splash-{port}.log"


def _is_running(pid):
    try:
        os.kill(pid, 0)
        return True
    except (ProcessLookupError, PermissionError):
        return False


def _is_splash_process(pid, port):
    if not _is_running(pid):
        return False
    try:
        cmdline = Path(f"/proc/{pid}/cmdline").read_bytes().replace(b"\0", b" ").decode()
    except OSError:
        try:
            cmdline = subprocess.check_output(["ps", "-p", str(pid), "-o", "command="], text=True).strip()
        except (OSError, subprocess.SubprocessError):
            return False
    return "uvicorn" in cmdline and "backend.app:app" in cmdline and f"--port {port}" in cmdline


def _start_background(root, python, env, port):
    pid_file, log_file = _runtime_paths(root, port)
    if pid_file.exists():
        try:
            old_pid = int(pid_file.read_text().strip())
        except (ValueError, OSError):
            old_pid = 0
        if old_pid and _is_splash_process(old_pid, port):
            print(f"Splash is already running (PID {old_pid}) at http://127.0.0.1:{port}")
            return 0
        pid_file.unlink(missing_ok=True)

    log = log_file.open("ab")
    kwargs = {"cwd": root, "env": env, "stdout": log, "stderr": subprocess.STDOUT}
    if sys.platform == "win32":
        kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS
    else:
        kwargs["start_new_session"] = True
    process = subprocess.Popen([str(python), "-m", "uvicorn", "backend.app:app", "--host", "127.0.0.1",
        "--port", str(port), "--ws-max-size", "100000"], **kwargs)
    log.close()
    pid_file.write_text(f"{process.pid}\n")

    # Wait briefly for startup and report failures instead of leaving a stale PID file.
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        if process.poll() is not None:
            pid_file.unlink(missing_ok=True)
            print(f"Splash failed to start. See {log_file}", file=sys.stderr)
            return process.returncode or 1
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/healthz", timeout=0.5):
                pass
            print(f"Splash is running at http://127.0.0.1:{port} (PID {process.pid})")
            print(f"Logs: {log_file}")
            return 0
        except (urllib.error.URLError, TimeoutError):
            time.sleep(0.25)
    print(f"Splash is starting (PID {process.pid}); logs: {log_file}")
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--data-dir", type=Path, help="Override the platform app-data directory")
    parser.add_argument("--background", action="store_true", help="Start Splash in the background")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("Port must be between 1 and 65535.")
    root = Path(__file__).resolve().parents[1]
    python = root / ".venv" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    if not python.exists() or not (root / "frontend/dist/index.html").exists():
        parser.error("Run python scripts/setup.py first.")
    env = dict(os.environ)
    if args.data_dir:
        env["SPLASH_DATA_DIR"] = str(args.data_dir.expanduser().resolve())
    if args.background:
        return _start_background(root, python, env, args.port)
    try:
        return subprocess.call([str(python), "-m", "uvicorn", "backend.app:app", "--host", "127.0.0.1",
            "--port", str(args.port), "--ws-max-size", "100000"], cwd=root, env=env)
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
