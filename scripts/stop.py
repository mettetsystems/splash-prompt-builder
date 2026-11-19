<<<<<<< HEAD
"""Stop a background Splash instance started with scripts/start.py --background."""
import argparse
import os
=======
"""Gracefully stop this checkout's Splash server (default port: 43827)."""

import argparse
>>>>>>> 4fe02f0277aa886c1cfa7080ad96f174d222dcbc
from pathlib import Path
import signal
import subprocess
import sys
import time


<<<<<<< HEAD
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
=======
ROOT = Path(__file__).resolve().parents[1]


def option(arguments, name, default):
    result = default
    for index, value in enumerate(arguments):
        if value == name:
            result = arguments[index + 1] if index + 1 < len(arguments) else None
        if value.startswith(name + "="):
            result = value.split("=", 1)[1]
    return result


def matches_server(process, root, port):
    """Match the actual entry point, checkout, and port, never just a PID/name."""
    command = process.cmdline()
    if not command or Path(process.cwd()).resolve() != root.resolve():
        return False
    if command[1:3] == ["-m", "backend.app"]:
        return len(command) == 3 and port == 43827
    if command[1:3] == ["-m", "uvicorn"]:
        arguments = command[3:]
    elif Path(command[0]).name.lower() in ("uvicorn", "uvicorn.exe"):
        arguments = command[1:]
    elif len(command) > 1 and Path(command[1]).name.lower() in ("uvicorn", "uvicorn.exe"):
        arguments = command[2:]
    else:
        return False
    if "backend.app:app" not in arguments:
        return False
    selected_port = option(arguments, "--port", None)
    if selected_port is None:
        # Direct Uvicorn launches retain Uvicorn's own default, unlike Splash's launchers.
        selected_port = process.environ().get("UVICORN_PORT", "8000")
    app_dir = option(arguments, "--app-dir", str(root))
    if app_dir is None or selected_port != str(port):
        return False
    directory = Path(app_dir)
    if not directory.is_absolute():
        directory = root / directory
    return directory.resolve() == root.resolve()


def find_servers(psutil, root, port):
    username = psutil.Process().username()
    matches = []
    for process in psutil.process_iter():
        try:
            if process.username() == username and matches_server(process, root, port):
                matches.append(process)
        except (psutil.NoSuchProcess, psutil.AccessDenied, OSError):
            continue
    # A reload/multi-worker supervisor owns its children. Signal only the parent.
    ids = {process.pid for process in matches}
    return [process for process in matches if not any(parent.pid in ids for parent in process.parents())]


def running(psutil, process):
    try:
        return process.is_running() and process.status() not in (psutil.STATUS_ZOMBIE, psutil.STATUS_DEAD)
    except psutil.NoSuchProcess:
        return False


def stop_server(psutil, process, root, port, timeout):
    # Process objects remember creation time, preventing signals to a reused PID.
    if not running(psutil, process):
        return
    if not matches_server(process, root, port):
        raise RuntimeError("The server identity changed; no shutdown signal was sent.")
    owned = [process, *process.children(recursive=True)]
    try:
        if sys.platform == "win32":
            if process.environ().get("SPLASH_CONSOLE_GROUP") != "1":
                raise RuntimeError("This Windows server was not started with the updated scripts/start.py. "
                                   "Stop it with Ctrl+C in its original terminal.")
            process.send_signal(signal.CTRL_BREAK_EVENT)
        else:
            process.send_signal(signal.SIGTERM)
    except psutil.NoSuchProcess:
        pass  # Still wait for the children captured before the server exited.
    deadline = time.monotonic() + timeout
    while True:
        alive = [child for child in owned if running(psutil, child)]
        if not alive:
            return
        if time.monotonic() >= deadline:
            pids = ", ".join(str(child.pid) for child in alive)
            raise RuntimeError(f"Shutdown is still pending after {timeout:g}s (PID(s): {pids}). "
                               "No processes were force-killed. Check the server terminal/log, "
                               "or retry with a longer --timeout.")
        time.sleep(min(.1, max(0, deadline - time.monotonic())))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=43827, help="Splash port to stop (default: 43827)")
    parser.add_argument("--timeout", type=int, default=30, help="Seconds to wait for cleanup (default: 30)")
    args = parser.parse_args(argv)
    if not 1 <= args.port <= 65535:
        parser.error("Port must be between 1 and 65535.")
    if args.timeout < 1:
        parser.error("Timeout must be at least one second.")
    try:
        import psutil
    except ImportError:
        python = ROOT / ".venv" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
        # Compare prefixes: venv executables may be symlinks to the system Python.
        if python.exists() and Path(sys.prefix).resolve() != (ROOT / ".venv").resolve():
            return subprocess.call([str(python), str(Path(__file__).resolve()), *(sys.argv[1:] if argv is None else argv)])
        print("The shutdown script needs psutil. Run scripts/setup.py to install Splash's dependencies.", file=sys.stderr)
        return 1
    try:
        servers = find_servers(psutil, ROOT, args.port)
        if not servers:
            print(f"No matching Splash server found for this checkout on port {args.port}. Nothing was stopped.")
            return 0
        if len(servers) != 1:
            raise RuntimeError("Multiple matching servers found. Stop them from their original terminals.")
        server = servers[0]
        print(f"Stopping Splash on port {args.port} (PID {server.pid}); waiting for server and worker cleanup...", flush=True)
        try:
            stop_server(psutil, server, ROOT, args.port, args.timeout)
        except psutil.NoSuchProcess:
            pass  # It exited between discovery and the signal.
        print("Splash stopped. Saved projects, drafts, and downloaded models are preserved.")
        return 0
    except (psutil.Error, OSError, RuntimeError) as exc:
        print(f"Could not complete shutdown: {exc}", file=sys.stderr)
        return 1
>>>>>>> 4fe02f0277aa886c1cfa7080ad96f174d222dcbc


if __name__ == "__main__":
    raise SystemExit(main())
