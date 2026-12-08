"""Unix-socket JSON control protocol for the daemon."""

from __future__ import annotations

import json
import logging
import os
import socket
import socketserver
import threading
from pathlib import Path
from typing import Any

from .errors import WpeError
from .protocol import PROTOCOL_VERSION, Command, ControlError, command_for, parse_fields


LOG = logging.getLogger("wallora.ipc")
MAX_REQUEST = 4 * 1024 * 1024


class _Handler(socketserver.StreamRequestHandler):
    def handle(self) -> None:
        try:
            line = self.rfile.readline(MAX_REQUEST)
            if not line:
                return
            request = json.loads(line.decode("utf-8"))
            if not isinstance(request, dict):
                raise ControlError("Request must be a JSON object")
            response = self.server.dispatch(request)  # type: ignore[attr-defined]
        except (WpeError, ValueError) as exc:
            # Expected: a bad request or a refusal with a message for the user.
            LOG.debug("IPC request refused: %s", exc)
            response = {"ok": False, "error": str(exc), "error_type": type(exc).__name__}
        except Exception as exc:
            # Unexpected: a bug.  The client still gets the message, but the log keeps the traceback.
            LOG.exception("IPC request failed")
            response = {"ok": False, "error": str(exc), "error_type": type(exc).__name__}
        try:
            self.wfile.write((json.dumps(response, ensure_ascii=False) + "\n").encode("utf-8"))
            self.wfile.flush()
        except OSError:
            pass


def _ping(daemon, command: Command, fields: dict) -> dict:
    return {"ok": True, "cmd": command.name, "pid": os.getpid(), "protocol": PROTOCOL_VERSION}


def _displays(daemon, command: Command, fields: dict) -> dict:
    return {"ok": True, "result": [d.to_dict() for d in daemon.displays]}


def _list(daemon, command: Command, fields: dict) -> dict:
    filters = {
        "wallpaper_type": fields["type"],
        "source": fields["source"],
        "search": fields["search"],
        "include_unsupported": fields["include_unsupported"],
    }
    wallpapers = daemon.command("list_wallpapers")(**filters)
    missing = [item.to_dict() for item in daemon.catalog.missing_items()] if fields["missing"] else []
    return {
        "ok": True,
        "result": {"wallpapers": wallpapers, "missing": missing, "steam": daemon.steam.to_dict()},
    }


def _stop(daemon, command: Command, fields: dict) -> dict:
    threading.Timer(0.3, daemon.request_stop).start()
    return {"ok": True, "result": {"stopping": True}}


_CUSTOM = {
    "ping": _ping,
    "version": _ping,
    "displays": _displays,
    "list": _list,
    "stop": _stop,
}


class ControlServer:
    def __init__(self, daemon, socket_path: Path) -> None:
        self.daemon = daemon
        self.socket_path = Path(socket_path)
        self._server: socketserver.ThreadingUnixStreamServer | None = None
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self.socket_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            self.socket_path.unlink()
        except OSError:
            pass
        server = socketserver.ThreadingUnixStreamServer(
            str(self.socket_path), _Handler, bind_and_activate=True
        )
        server.daemon_threads = True
        server.dispatch = self.dispatch  # type: ignore[attr-defined]
        try:
            os.chmod(self.socket_path, 0o600)
        except OSError:
            pass
        self._server = server
        self._thread = threading.Thread(target=server.serve_forever, name="wallora-ipc", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        if self._server:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=3)
            self._thread = None
        try:
            self.socket_path.unlink()
        except OSError:
            pass

    def dispatch(self, request: dict[str, Any]) -> dict[str, Any]:
        command = command_for(str(request.get("cmd") or "").strip())
        if command.changes:
            details = {k: v for k, v in request.items() if k in {"display", "ref", "key", "value", "preset"}}
            LOG.info("command %s %s", command.name, details)
        fields = parse_fields(command, request)
        custom = _CUSTOM.get(command.name)
        if custom is not None:
            return custom(self.daemon, command, fields)
        if command.method is None:
            raise ControlError(f"Command {command.name!r} has no handler")
        return {"ok": True, "result": self.daemon.command(command.method)(**fields)}

def send_request(socket_path: Path, request: dict[str, Any], timeout: float = 30.0) -> dict[str, Any]:
    payload = (json.dumps(request, ensure_ascii=False) + "\n").encode("utf-8")
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
        sock.settimeout(timeout)
        sock.connect(str(socket_path))
        sock.sendall(payload)
        chunks: list[bytes] = []
        while True:
            data = sock.recv(65536)
            if not data:
                break
            chunks.append(data)
            if b"\n" in data:
                break
    if not chunks:
        raise ControlError("The daemon closed the connection without a response")
    raw = b"".join(chunks).split(b"\n", 1)[0]
    response = json.loads(raw.decode("utf-8"))
    if not isinstance(response, dict):
        raise ControlError("Invalid response from daemon")
    return response


def socket_alive(socket_path: Path, timeout: float = 1.0) -> bool:
    try:
        response = send_request(socket_path, {"cmd": "ping"}, timeout=timeout)
        return bool(response.get("ok"))
    except (OSError, ValueError, ControlError):
        return False
