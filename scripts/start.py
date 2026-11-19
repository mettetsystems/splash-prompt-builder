"""Start Splash from its virtual environment on loopback only."""
import argparse
import errno
import json
import os
from pathlib import Path
import signal
<<<<<<< HEAD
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
=======
import socket
import subprocess
import sys
from urllib.error import URLError
from urllib.request import urlopen
>>>>>>> 4fe02f0277aa886c1cfa7080ad96f174d222dcbc


def port_status(port):
    """Check before starting Uvicorn, whose lifespan may already load a model."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        if os.name != 'nt':
            # Match asyncio's POSIX listener behavior: connections in TIME_WAIT
            # after a clean shutdown must not prevent an immediate restart.
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            listener.bind(('127.0.0.1', port))
        except OSError as exc:
            if exc.errno not in (errno.EADDRINUSE, errno.EACCES):
                raise
        else:
            return 'available'
    try:
        with urlopen(f'http://127.0.0.1:{port}/healthz', timeout=2) as response:
            health = json.load(response)
        if health.get('status') == 'healthy' and health.get('version') == '2.0.0' and health.get('engine') == 'diffusion':
            return 'splash'
    except (OSError, URLError, ValueError, AttributeError):
        pass
    return 'occupied'


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=43827, help="Splash port (default: 43827)")
    parser.add_argument("--data-dir", type=Path, help="Override the platform app-data directory")
<<<<<<< HEAD
    parser.add_argument("--background", action="store_true", help="Start Splash in the background")
    args = parser.parse_args()
=======
    parser.add_argument("--no-model", action="store_true", help="Open the editor without automatically loading the saved model")
    args = parser.parse_args(argv)
>>>>>>> 4fe02f0277aa886c1cfa7080ad96f174d222dcbc
    if not 1 <= args.port <= 65535:
        parser.error("Port must be between 1 and 65535.")
    try:
        status = port_status(args.port)
    except OSError as exc:
        parser.error(f"Could not check port {args.port}: {exc}")
    if status == 'splash':
        print(f"Splash is already running at http://127.0.0.1:{args.port}/. Open that address in your browser.\n"
              "No second server or model worker was started. Stop the existing server before restarting or changing its data directory.")
        return 0
    if status == 'occupied':
        print(f"Port {args.port} is occupied by another application or is unavailable. Stop that application or use --port with a free port.\n"
              "Splash was not started; no model weights were loaded.", file=sys.stderr)
        return 1
    root = Path(__file__).resolve().parents[1]
    python = root / ".venv" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    if not python.exists() or not (root / "frontend/dist/index.html").exists():
        parser.error("Run python scripts/setup.py first.")
    env = dict(os.environ)
    if args.no_model:
        env["SPLASH_SKIP_MODEL_LOAD"] = "1"
    if args.data_dir:
        env["SPLASH_DATA_DIR"] = str(args.data_dir.expanduser().resolve())
<<<<<<< HEAD
    if args.background:
        return _start_background(root, python, env, args.port)
=======
    options = {}
    if sys.platform == "win32":
        # A dedicated console group lets stop.py request graceful Uvicorn cleanup;
        # TerminateProcess would bypass the application's shutdown handlers.
        env["SPLASH_CONSOLE_GROUP"] = "1"
        options["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    process = subprocess.Popen([str(python), "-m", "uvicorn", "backend.app:app", "--host", "127.0.0.1",
        "--port", str(args.port), "--ws-max-size", "100000"], cwd=root, env=env, **options)
>>>>>>> 4fe02f0277aa886c1cfa7080ad96f174d222dcbc
    try:
        return process.wait()
    except KeyboardInterrupt:
        # POSIX terminals deliver Ctrl+C to both processes. Windows' separate
        # group needs forwarding. Keep the launcher alive until cleanup finishes.
        if sys.platform == "win32" and process.poll() is None:
            process.send_signal(signal.CTRL_BREAK_EVENT)
        try:
            process.wait()
        except KeyboardInterrupt:
            print("Shutdown is still in progress; check the server log before restarting.", file=sys.stderr)
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
