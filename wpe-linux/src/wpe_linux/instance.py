"""Single-instance guard for the daemon.

Two daemons running at once fight over the same wallpapers: each one sweeps
the renderers it does not own, so they keep killing each other's processes.
systemd, the XDG autostart entry and ``ensure_daemon`` can all start the
daemon at the same moment, which is why this uses a real lock instead of the
socket probe alone.
"""

from __future__ import annotations

import fcntl
import logging
import os
import signal
import time

from . import paths

LOG = logging.getLogger("wpe_linux.instance")

_lock_handle = None  # keep the descriptor open for the daemon's lifetime


def _alive(pid: int) -> bool:
    try:
        with open(f"/proc/{pid}/stat", encoding="utf-8") as handle:
            state = handle.read().rsplit(")", 1)[1].split()[0]
    except (OSError, IndexError):
        return False
    return state not in {"Z", "X"}


def _is_wpe_daemon(pid: int) -> bool:
    """True only for a real `wpe-linux daemon` process.

    The match is on the program being run (the wpe-linux launcher, or
    `python -m wpe_linux`) followed by the `daemon` argument. Matching on any
    text in the command line would also hit shells that merely mention it.
    """
    try:
        with open(f"/proc/{pid}/cmdline", "rb") as handle:
            args = [a.decode("utf-8", errors="replace") for a in handle.read().split(b"\0") if a]
    except OSError:
        return False
    for i, arg in enumerate(args[:3]):
        name = os.path.basename(arg)
        is_launcher = name == "wpe-linux"
        is_module = name == "wpe_linux" and i > 0 and args[i - 1] == "-m"
        if is_launcher or is_module:
            return len(args) > i + 1 and args[i + 1] == "daemon"
    return False


def _all_wpe_daemons() -> set[int]:
    """Every running wpe-linux daemon, found by scanning /proc.

    A pid file is not enough: an old daemon that lost its pid file (or was
    started before pid files existed) keeps running and keeps restoring its
    stale wallpaper.
    """
    found: set[int] = set()
    try:
        entries = os.listdir("/proc")
    except OSError:
        return found
    for entry in entries:
        if entry.isdigit() and int(entry) != os.getpid() and _is_wpe_daemon(int(entry)):
            found.add(int(entry))
    return found


def _retire_previous_daemon(timeout: float = 10.0) -> None:
    """Stop every wpe-linux daemon other than this one.

    Called only after this process took the lock, so no daemon of the current
    version is alive; anything else is an old daemon that must not keep running.
    """
    pids = _all_wpe_daemons()
    try:
        pid_file_pid = int(paths.pid_file().read_text(encoding="utf-8").strip())
        if pid_file_pid != os.getpid() and _alive(pid_file_pid) and _is_wpe_daemon(pid_file_pid):
            pids.add(pid_file_pid)
    except (OSError, ValueError):
        pass
    for pid in sorted(pids):
        if not _alive(pid):
            continue
        LOG.warning("Stopping previous wpe-linux daemon (pid %s) before starting", pid)
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError:
            continue
        deadline = time.monotonic() + timeout
        while _alive(pid) and time.monotonic() < deadline:
            time.sleep(0.1)
        if _alive(pid):
            LOG.warning("Previous daemon %s ignored SIGTERM; killing it", pid)
            try:
                os.kill(pid, signal.SIGKILL)
            except OSError:
                pass
            deadline = time.monotonic() + 3.0
            while _alive(pid) and time.monotonic() < deadline:
                time.sleep(0.05)


def acquire() -> bool:
    """Take the daemon lock. False means another daemon already owns it."""
    global _lock_handle
    paths.ensure_runtime_dirs()
    handle = open(paths.runtime_dir() / "daemon.lock", "a+", encoding="utf-8")
    try:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        handle.close()
        return False
    _lock_handle = handle
    _retire_previous_daemon()
    return True
