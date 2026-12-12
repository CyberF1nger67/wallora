"""Control-socket protocol tests."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from wallora import ipc


class FakeSteam:
    def to_dict(self) -> dict:
        return {"installed_count": 1}


class FakeCatalog:
    def missing_items(self):
        return []


class FakeDaemon:
    def __init__(self) -> None:
        self.steam = FakeSteam()
        self.catalog = FakeCatalog()
        self.calls: list[tuple[str, tuple, dict]] = []
        self.stopped = False

    def command(self, name: str):
        """Same contract as Daemon.command: the bound method behind an IPC command name."""
        return getattr(self, name)

    def status(self) -> dict:
        return {"version": "test"}

    def list_wallpapers(self, **filters) -> list[dict]:
        self.calls.append(("list", (), filters))
        return [{"ref": "workshop:1"}]

    def apply(self, display, ref, overrides=None) -> dict:
        self.calls.append(("apply", (display, ref), overrides or {}))
        return {"applied": {"ref": ref}, "displays": [display], "errors": {}}

    def set_setting(self, key, value, display=None) -> dict:
        self.calls.append(("set", (key, value, display), {}))
        return {"key": key, "value": value, "displays": ["DP-1"]}

    def request_stop(self, *_) -> None:
        self.stopped = True

    def open_downloads(self) -> dict:
        return {"opened": True}


class DispatchTests(unittest.TestCase):
    def setUp(self) -> None:
        self.daemon = FakeDaemon()
        self.server = ipc.ControlServer(self.daemon, Path("/nonexistent/socket"))

    def test_ping(self) -> None:
        response = self.server.dispatch({"cmd": "ping"})
        self.assertTrue(response["ok"])

    def test_status(self) -> None:
        response = self.server.dispatch({"cmd": "status"})
        self.assertEqual(response["result"]["version"], "test")

    def test_list_passes_filters(self) -> None:
        response = self.server.dispatch(
            {"cmd": "list", "type": "scene", "source": "workshop", "search": "city"}
        )
        self.assertEqual(response["result"]["wallpapers"], [{"ref": "workshop:1"}])
        self.assertEqual(
            self.daemon.calls[0][2],
            {
                "wallpaper_type": "scene",
                "source": "workshop",
                "search": "city",
                "include_unsupported": True,
            },
        )

    def test_apply_uses_ref(self) -> None:
        response = self.server.dispatch(
            {"cmd": "apply", "display": "DP-1", "ref": "workshop:2", "overrides": {"fps": 60}}
        )
        self.assertTrue(response["ok"])
        self.assertEqual(self.daemon.calls[0], ("apply", ("DP-1", "workshop:2"), {"fps": 60}))

    def test_unknown_command(self) -> None:
        with self.assertRaises(ipc.ControlError):
            self.server.dispatch({"cmd": "nope"})


class SocketTests(unittest.TestCase):
    def test_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            socket_path = Path(directory) / "control.sock"
            server = ipc.ControlServer(FakeDaemon(), socket_path)
            server.start()
            try:
                self.assertTrue(ipc.socket_alive(socket_path, timeout=2))
                response = ipc.send_request(socket_path, {"cmd": "ping"}, timeout=2)
                self.assertTrue(response["ok"])
            finally:
                server.stop()
            self.assertFalse(ipc.socket_alive(socket_path, timeout=0.3))

    def test_socket_is_private(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            socket_path = Path(directory) / "control.sock"
            server = ipc.ControlServer(FakeDaemon(), socket_path)
            server.start()
            try:
                self.assertEqual(socket_path.stat().st_mode & 0o777, 0o600)
            finally:
                server.stop()


if __name__ == "__main__":
    unittest.main()
