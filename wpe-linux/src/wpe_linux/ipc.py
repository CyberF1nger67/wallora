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


LOG = logging.getLogger("wpe-linux.ipc")
MAX_REQUEST = 4 * 1024 * 1024


class ControlError(RuntimeError):
    pass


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
        except Exception as exc:  # noqa: BLE001 - errors are part of the protocol
            LOG.debug("IPC request failed", exc_info=True)
            response = {"ok": False, "error": str(exc), "error_type": type(exc).__name__}
        try:
            self.wfile.write((json.dumps(response, ensure_ascii=False) + "\n").encode("utf-8"))
            self.wfile.flush()
        except OSError:
            pass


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
        self._thread = threading.Thread(target=server.serve_forever, name="wpe-ipc", daemon=True)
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
        cmd = str(request.get("cmd") or "").strip()
        daemon = self.daemon
        if cmd not in {"ping", "version", "status"}:
            # Every command that changes something is logged, so a wallpaper that
            # appears on its own can be traced to the command that set it.
            details = {k: v for k, v in request.items() if k in {"display", "ref", "key", "value", "preset"}}
            LOG.info("command %s %s", cmd, details)
        if cmd in {"ping", "version"}:
            return {"ok": True, "cmd": cmd, "pid": os.getpid()}
        if cmd == "status":
            return {"ok": True, "result": daemon.status()}
        if cmd == "list":
            filters = {
                "wallpaper_type": request.get("type") or None,
                "source": request.get("source") or None,
                "search": request.get("search") or None,
                "include_unsupported": bool(request.get("include_unsupported", True)),
            }
            result = daemon.list_wallpapers(**filters)
            missing = []
            if request.get("missing"):
                missing = [item.to_dict() for item in daemon.catalog.missing_items()]
            return {
                "ok": True,
                "result": {
                    "wallpapers": result,
                    "missing": missing,
                    "steam": daemon.steam.to_dict(),
                },
            }
        if cmd == "displays":
            return {"ok": True, "result": [d.to_dict() for d in daemon.displays]}
        if cmd == "doctor":
            return {"ok": True, "result": daemon.doctor()}
        if cmd == "apply":
            result = daemon.apply(
                request.get("display"),
                request.get("ref") or request.get("wallpaper"),
                request.get("overrides") or None,
            )
            return {"ok": True, "result": result}
        if cmd == "clear":
            return {"ok": True, "result": daemon.clear(request.get("display"))}
        if cmd == "delete":
            return {"ok": True, "result": daemon.delete_wallpaper(
                str(request.get("ref") or ""), bool(request.get("confirm")))}
        if cmd == "pause":
            return {"ok": True, "result": daemon.pause()}
        if cmd == "resume":
            return {"ok": True, "result": daemon.resume()}
        if cmd == "set":
            return {
                "ok": True,
                "result": daemon.set_setting(
                    str(request.get("key")), request.get("value"), request.get("display")
                ),
            }
        if cmd == "preset":
            return {
                "ok": True,
                "result": daemon.apply_preset(str(request.get("preset")), request.get("display")),
            }
        if cmd == "property":
            return {
                "ok": True,
                "result": daemon.set_property(
                    str(request.get("display")), str(request.get("key")), str(request.get("value"))
                ),
            }
        if cmd == "wallpaper-settings":
            return {"ok": True, "result": daemon.get_wallpaper_settings(str(request.get("ref") or ""))}
        if cmd == "get-global":
            return {"ok": True, "result": daemon.get_global_settings()}
        if cmd == "set-global":
            return {
                "ok": True,
                "result": daemon.set_global_settings(
                    request.get("values") if isinstance(request.get("values"), dict) else {}
                ),
            }
        if cmd == "set-wallpaper-settings":
            return {
                "ok": True,
                "result": daemon.set_wallpaper_settings(
                    str(request.get("ref") or ""),
                    request.get("values") if isinstance(request.get("values"), dict) else None,
                    reset=bool(request.get("reset")),
                ),
            }
        if cmd == "rescan":
            return {"ok": True, "result": daemon.rescan()}
        if cmd == "reload":
            return {"ok": True, "result": daemon.reload()}
        if cmd == "restart":
            return {"ok": True, "result": daemon.restart(request.get("display"))}
        if cmd == "open-downloads":
            return {"ok": True, "result": daemon.open_downloads()}
        if cmd == "stop":
            threading.Timer(0.3, daemon.request_stop).start()
            return {"ok": True, "result": {"stopping": True}}
        raise ControlError(f"Unknown command {cmd!r}")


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
