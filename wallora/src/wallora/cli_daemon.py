"""Daemon control commands: start, stop, restart and status."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import time

from . import paths
from .config import Config
from .cli_client import ERR, OK, WARN, _print_status, _running, ensure_daemon, paint, request


def cmd_start(args: argparse.Namespace) -> int:
    if ensure_daemon(quiet=False):
        print(paint("wallora is running.", OK))
        return 0
    return 1


def _daemon_pid() -> int | None:
    try:
        return int(paths.pid_file().read_text().strip())
    except (OSError, ValueError):
        return None


def _pid_alive(pid: int) -> bool:
    """True while *pid* runs; a zombie (exited but not reaped) counts as gone."""
    try:
        with open(f"/proc/{pid}/stat", encoding="utf-8") as handle:
            state = handle.read().rsplit(")", 1)[1].split()[0]
        return state != "Z"
    except (OSError, IndexError):
        return False


def _unit_active() -> bool:
    if not shutil.which("systemctl"):
        return False
    try:
        result = subprocess.run(
            ["systemctl", "--user", "is-active", "--quiet", "wallora.service"],
            check=False, timeout=10,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return result.returncode == 0


def _kill_leftover_renderers() -> int:
    """Kill renderer/helper processes that survived the daemon. Returns the number killed."""
    from .engine import kill_stray_renderers

    config = Config.load()
    killed = 0
    binary = paths.find_engine_binary(config.engine.get("binary"))
    helper = paths.find_x11_helper()
    for path in (binary, helper):
        if path is not None:
            killed += len(kill_stray_renderers(path, set()))
    return killed


def cmd_stop(args: argparse.Namespace) -> int:
    pid = _daemon_pid()
    if _unit_active():
        # Stop through systemd: a plain exit would be restarted by Restart=on-failure
        # only if the daemon crashed, and systemd knows the unit is meant to be off.
        try:
            subprocess.run(["systemctl", "--user", "stop", "wallora.service"], check=False, timeout=30)
        except (OSError, subprocess.TimeoutExpired) as exc:
            print(paint(f"systemctl did not stop the service: {exc}", ERR))
    elif _running():
        request("stop", auto_start=False)
    else:
        print("wallora is not running.")

    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        if not _running() and not (pid and _pid_alive(pid)):
            break
        time.sleep(0.1)

    if _running() or (pid and _pid_alive(pid)):
        print("wallora did not stop in time. See the daemon log.")
        return 1

    killed = _kill_leftover_renderers()
    if killed:
        print(f"Killed {killed} leftover renderer process group(s).")
    print("wallora stopped.")
    return 0


def cmd_restart(args: argparse.Namespace) -> int:
    if _running():
        request("restart", display=args.display)
        print("Renderers restarted.")
        return 0
    return cmd_start(args)


def cmd_status(args: argparse.Namespace) -> int:
    if not _running():
        if args.json:
            print(json.dumps({"running": False}, indent=2))
        else:
            print(paint("wallora is not running.", WARN))
            print("Start it with `wallora daemon` or `systemctl --user start wallora`.")
        return 1
    result = request("status")
    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return 0
    _print_status(result)
    return 0
