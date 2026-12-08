"""Track Niri's window and workspace state from its IPC event stream.

Instead of asking `niri msg` every couple of seconds, the daemon keeps one
connection to Niri's socket open.  Niri sends the current state first and then
one JSON line per change.  The latest state is folded into the same per-output
levels that `displays.niri_window_levels` computes from polled data.

Event names follow niri-ipc.  Anything unrecognised is ignored, and the daemon
falls back to polling until the initial state has arrived.
"""

from __future__ import annotations

import json
import logging
import os
import socket
import subprocess
import threading
import time
from typing import Callable

from .displays import niri_window_levels

LOG = logging.getLogger("wpe-linux.niri")


class NiriWatcher:
    def __init__(self, on_change: Callable[[], None] | None = None, socket_path: str | None = None) -> None:
        self._socket_path = socket_path or os.environ.get("NIRI_SOCKET")
        self._on_change = on_change
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._connected = False
        self._workspaces: list[dict] = []
        self._windows: dict[int, dict] = {}
        self._outputs: dict = {}
        self._have_workspaces = False
        self._have_windows = False

    # ----- lifecycle ----------------------------------------------------

    def start(self) -> bool:
        if not self._socket_path or self._thread is not None:
            return False
        self._thread = threading.Thread(target=self._run, name="niri-events", daemon=True)
        self._thread.start()
        return True

    def stop(self) -> None:
        self._stop.set()

    @property
    def ready(self) -> bool:
        """True once the connection is up and the initial state has arrived."""
        with self._lock:
            return self._connected and self._have_workspaces and self._have_windows

    # ----- queries ------------------------------------------------------

    def levels(self, names: list[str]) -> dict[str, str]:
        with self._lock:
            workspaces = json.dumps(self._workspaces)
            windows = json.dumps(list(self._windows.values()))
            outputs_state = self._outputs
        if not outputs_state:
            # The event stream does not always send the output sizes, and a
            # fullscreen window can only be recognised by comparing its size
            # with its output. Ask Niri directly for them.
            outputs_state = self._fetch_outputs()
        return niri_window_levels(workspaces, windows, names, json.dumps(outputs_state))

    @staticmethod
    def _fetch_outputs() -> dict:
        try:
            out = subprocess.run(
                ["niri", "msg", "--json", "outputs"],
                capture_output=True, text=True, timeout=2, check=False,
            ).stdout
            data = json.loads(out or "{}")
        except (OSError, ValueError, subprocess.TimeoutExpired):
            return {}
        return data if isinstance(data, dict) else {}

    # ----- event handling -----------------------------------------------

    def handle_event(self, event: dict) -> None:
        """Apply one decoded event. Public so it can be tested without a socket."""
        changed = False
        with self._lock:
            if "WorkspacesChanged" in event:
                self._workspaces = list(event["WorkspacesChanged"].get("workspaces") or [])
                self._have_workspaces = True
                changed = True
            elif "WorkspaceActivated" in event:
                data = event["WorkspaceActivated"] or {}
                target = next((w for w in self._workspaces if w.get("id") == data.get("id")), None)
                if target is not None:
                    for ws in self._workspaces:
                        if ws.get("output") == target.get("output"):
                            ws["is_active"] = ws.get("id") == target.get("id")
                    changed = True
            elif "WindowsChanged" in event:
                windows = event["WindowsChanged"].get("windows") or []
                self._windows = {w["id"]: w for w in windows if isinstance(w, dict) and "id" in w}
                self._have_windows = True
                changed = True
            elif "WindowOpenedOrChanged" in event:
                win = (event["WindowOpenedOrChanged"] or {}).get("window") or {}
                if "id" in win:
                    self._windows[win["id"]] = win
                    changed = True
            elif "WindowClosed" in event:
                wid = (event["WindowClosed"] or {}).get("id")
                if self._windows.pop(wid, None) is not None:
                    changed = True
            elif "WindowLayoutsChanged" in event:
                for item in (event["WindowLayoutsChanged"] or {}).get("changes") or []:
                    if isinstance(item, list) and len(item) == 2 and item[0] in self._windows:
                        self._windows[item[0]]["layout"] = item[1]
                        changed = True
            elif "OutputsChanged" in event:
                self._outputs = (event["OutputsChanged"] or {}).get("outputs") or {}
                changed = True
        if changed and self._on_change is not None:
            self._on_change()

    # ----- socket loop --------------------------------------------------

    def _connect(self):
        """Open the event stream. Returns (socket, reader) or None.

        One buffered reader is used for the handshake and the events, so bytes
        that arrive together with the reply are not lost.
        """
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.settimeout(5)
        try:
            sock.connect(self._socket_path)
            sock.sendall(b'"EventStream"\n')
            reader = sock.makefile("rb")
            reply = reader.readline()
        except OSError as exc:
            LOG.debug("Niri event stream unavailable: %s", exc)
            sock.close()
            return None
        if not reply or b"Err" in reply:
            LOG.warning("Niri refused the event stream: %s", reply[:200])
            sock.close()
            return None
        sock.settimeout(None)
        return sock, reader

    def _run(self) -> None:
        backoff = 1.0
        while not self._stop.is_set():
            opened = self._connect()
            if opened is None:
                self._stop.wait(backoff)
                backoff = min(30.0, backoff * 2)
                continue
            sock, reader = opened
            backoff = 1.0
            with self._lock:
                self._connected = True
            try:
                for line in reader:
                    if self._stop.is_set():
                        break
                    try:
                        event = json.loads(line)
                    except ValueError:
                        continue
                    if isinstance(event, dict):
                        self.handle_event(event)
            except OSError:
                pass
            finally:
                with self._lock:
                    self._connected = False
                    self._have_workspaces = False
                    self._have_windows = False
                sock.close()
            if not self._stop.is_set():
                time.sleep(1.0)
