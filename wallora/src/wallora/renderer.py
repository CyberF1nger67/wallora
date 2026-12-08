"""Renderer processes: start, pause, resume, stop and cleanup of stray processes.

Each wallpaper runs as its own process group, so pausing and stopping reach the
renderer's helper processes as well.
"""

from __future__ import annotations

import logging
import os
import signal
import subprocess
import time
from pathlib import Path
from typing import TYPE_CHECKING

from .errors import EngineError

if TYPE_CHECKING:
    from .engine import EngineSpec

LOG = logging.getLogger("wpe-linux.engine")


def _group_exists(pgid: int) -> bool:
    """True while any process (including zombies not yet reaped) is in group *pgid*."""
    try:
        os.killpg(pgid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def _signal_group(pgid: int, sig: int) -> None:
    try:
        os.killpg(pgid, sig)
    except OSError:
        pass


def _wait_group_gone(pgid: int, proc: subprocess.Popen | None, timeout: float) -> None:
    deadline = time.monotonic() + timeout
    while True:
        if proc is not None:
            # Reap the leader as soon as it exits so it does not linger as a zombie.
            proc.poll()
        if not _group_exists(pgid) or time.monotonic() >= deadline:
            return
        time.sleep(0.05)


def _terminate_group(pgid: int, proc: subprocess.Popen | None, timeout: float) -> None:
    """Stop every process in group *pgid*: SIGTERM first, SIGKILL if they ignore it."""
    # A SIGSTOPped process cannot handle SIGTERM until it is resumed.
    _signal_group(pgid, signal.SIGCONT)
    _signal_group(pgid, signal.SIGTERM)
    _wait_group_gone(pgid, proc, timeout)
    if _group_exists(pgid):
        _signal_group(pgid, signal.SIGKILL)
        _wait_group_gone(pgid, proc, 3.0)


def _renderer_groups(binary: Path) -> set[int]:
    """Process groups of every running process executing the renderer *binary*.

    Only the exact binary counts. Matching a whole directory is unsafe: the
    binary is often found in shared folders such as ~/.local/bin or /usr/local/bin.
    """
    target = str(binary.resolve())
    groups: set[int] = set()
    try:
        entries = os.listdir("/proc")
    except OSError:
        return groups
    for entry in entries:
        if not entry.isdigit():
            continue
        try:
            if os.readlink(f"/proc/{entry}/exe") == target:
                groups.add(os.getpgid(int(entry)))
        except OSError:
            continue
    return groups


def descendant_groups(roots: set[int]) -> set[int]:
    """Process groups of every descendant of the processes in *roots*.

    A renderer starts helper processes of its own binary, sometimes in a new
    session (setsid). They belong to the renderer, so they must not be treated
    as strays.
    """
    children: dict[int, list[tuple[int, int]]] = {}
    try:
        entries = os.listdir("/proc")
    except OSError:
        return set()
    for entry in entries:
        if not entry.isdigit():
            continue
        try:
            with open(f"/proc/{entry}/stat", encoding="utf-8") as handle:
                fields = handle.read().rsplit(")", 1)[1].split()
            ppid, pgrp = int(fields[1]), int(fields[2])
        except (OSError, IndexError, ValueError):
            continue
        children.setdefault(ppid, []).append((int(entry), pgrp))
    groups: set[int] = set()
    seen = set(roots)
    stack = list(roots)
    while stack:
        pid = stack.pop()
        for child, pgrp in children.get(pid, []):
            groups.add(pgrp)
            if child not in seen:
                seen.add(child)
                stack.append(child)
    return groups


def kill_stray_renderers(binary: Path, keep: set[int]) -> list[int]:
    """Kill every renderer group running *binary* that is not in *keep*.

    Catches renderers left behind by an earlier daemon, by a crash whose child
    processes survived, or by any path that dropped a process without stopping it.
    """
    own = os.getpgrp()
    victims = sorted(g for g in _renderer_groups(binary) if g not in keep and g != own)
    for pgid in victims:
        _terminate_group(pgid, None, 2.0)
    return victims


class EngineProcess:
    def __init__(self, spec: EngineSpec) -> None:
        self.spec = spec
        self.process: subprocess.Popen | None = None
        self.state = "stopped"
        self.started_at = 0.0
        self.last_exit: int | None = None
        self.last_error: str | None = None
        self.restarts = 0
        self._log_handle = None
        self._helper: subprocess.Popen | None = None
        # Process group of the renderer (start_new_session makes the leader its id).
        # Kept separately from self.process because poll() may reap the leader
        # while its children are still running.
        self.pgid: int | None = None
        # Monotonic time after which a freshly started renderer is paused, so it
        # can draw its first frame before SIGSTOP freezes it (see Daemon.tick).
        self.pause_after: float | None = None

    @property
    def pid(self) -> int | None:
        return self.process.pid if self.process and self.process.poll() is None else None

    @property
    def alive(self) -> bool:
        return self.process is not None and self.process.poll() is None

    def start(self) -> None:
        self.stop()
        self.spec.log_path.parent.mkdir(parents=True, exist_ok=True)
        self._log_handle = open(self.spec.log_path, "ab", buffering=0)
        self._log_handle.write(
            f"\n===== {time.strftime('%Y-%m-%d %H:%M:%S')} starting =====\n".encode()
        )
        self._log_handle.write((self.spec.preview() + "\n").encode())
        self._log_handle.flush()
        try:
            self.process = subprocess.Popen(
                self.spec.command,
                env=self.spec.env,
                stdin=subprocess.DEVNULL,
                stdout=self._log_handle,
                stderr=subprocess.STDOUT,
                start_new_session=True,
                close_fds=True,
            )
        except OSError as exc:
            self.state = "failed"
            self.last_error = f"Failed to launch renderer: {exc}"
            if self._log_handle:
                self._log_handle.write((self.last_error + "\n").encode())
                self._log_handle.close()
                self._log_handle = None
            raise EngineError(self.last_error) from exc
        if getattr(self.spec, "nice", 0):
            try:
                os.setpriority(os.PRIO_PROCESS, self.process.pid, int(self.spec.nice))
            except OSError:
                pass
        self.state = "running"
        self.started_at = time.time()
        self.last_exit = None
        self.last_error = None
        self.pause_after = None
        self.pgid = self.process.pid
        if self.spec.helper_command:
            helper = list(self.spec.helper_command)
            helper[helper.index("{pid}")] = str(self.process.pid)
            helper_log = self.spec.log_path.with_suffix(".helper.log")
            try:
                with open(helper_log, "ab", buffering=0) as handle:
                    self._helper = subprocess.Popen(
                        helper,
                        env=self.spec.env,
                        stdin=subprocess.DEVNULL,
                        stdout=handle,
                        stderr=subprocess.STDOUT,
                        start_new_session=True,
                    )
            except OSError as exc:
                self.last_error = f"X11 desktop helper failed: {exc}"

    @property
    def owned_groups(self) -> set[int]:
        """Process groups this object is responsible for (renderer and its helper)."""
        groups: set[int] = set()
        if self.pgid is not None:
            groups.add(self.pgid)
        if self._helper is not None:
            groups.add(self._helper.pid)
        return groups

    def stop(self, timeout: float = 3.0) -> None:
        """Stop the renderer and everything it started, even if the leader already exited."""
        if self._helper is not None:
            _terminate_group(self._helper.pid, self._helper, 1.0)
        self._helper = None
        if self.pgid is not None:
            _terminate_group(self.pgid, self.process, timeout)
        if self.process:
            self.last_exit = self.process.poll()
        self.process = None
        self.pgid = None
        self.state = "stopped"
        if self._log_handle:
            try:
                self._log_handle.write(
                    f"===== {time.strftime('%Y-%m-%d %H:%M:%S')} stopped =====\n".encode()
                )
                self._log_handle.close()
            except OSError:
                pass
            self._log_handle = None

    def pause(self) -> None:
        # Freeze the whole group: web wallpapers run in child processes too.
        if self.pgid is not None and _group_exists(self.pgid):
            _signal_group(self.pgid, signal.SIGSTOP)
            self.state = "paused"

    def resume(self) -> None:
        if self.pgid is not None and _group_exists(self.pgid):
            _signal_group(self.pgid, signal.SIGCONT)
            self.state = "running"

    def poll(self) -> int | None:
        if self.process is None:
            return self.last_exit
        code = self.process.poll()
        if code is not None:
            self.last_exit = code
            self.process = None
            if self.state != "stopped":
                self.state = "exited" if code == 0 else "failed"
            if code != 0:
                tail = self.tail_log(12)
                self.last_error = f"Renderer exited with code {code}" + (f":\n{tail}" if tail else "")
        return code

    def tail_log(self, lines: int = 30) -> str:
        try:
            with open(self.spec.log_path, "r", encoding="utf-8", errors="replace") as handle:
                content = handle.readlines()
            return "".join(content[-lines:]).strip()
        except OSError:
            return ""

    def status(self) -> dict:
        return {
            "display": self.spec.display.name,
            "state": self.state,
            "pid": self.pid,
            "backend": self.spec.backend,
            "wallpaper": self.spec.wallpaper.to_dict(),
            "fps": self.spec.settings.get("fps"),
            "muted": self.spec.settings.get("muted"),
            "started_at": self.started_at,
            "uptime": round(time.time() - self.started_at, 1) if self.started_at else 0,
            "restarts": self.restarts,
            "last_exit": self.last_exit,
            "last_error": self.last_error,
            "warnings": self.spec.warnings,
            "command": self.spec.command,
            "log": str(self.spec.log_path),
        }

