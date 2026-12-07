"""The daemon must find Niri's socket even when systemd did not pass NIRI_SOCKET."""

from __future__ import annotations

import os
import socket
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from wpe_linux import session


class NiriSocketDiscoveryTests(unittest.TestCase):
    def _socket(self, path: Path) -> socket.socket:
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.bind(str(path))
        return sock

    def test_finds_socket_for_current_wayland_display(self):
        with tempfile.TemporaryDirectory() as tmp:
            runtime = Path(tmp)
            other = self._socket(runtime / "niri.wayland-2.100.sock")
            mine = self._socket(runtime / "niri.wayland-1.200.sock")
            try:
                env = {"XDG_RUNTIME_DIR": str(runtime), "WAYLAND_DISPLAY": "wayland-1"}
                with mock.patch.dict(os.environ, env, clear=True):
                    found = session._discover_niri_socket()
                    self.assertEqual(found, str(runtime / "niri.wayland-1.200.sock"))
                    self.assertEqual(os.environ["NIRI_SOCKET"], found)
            finally:
                mine.close()
                other.close()

    def test_existing_niri_socket_is_kept(self):
        with mock.patch.dict(os.environ, {"NIRI_SOCKET": "/x/niri.sock"}, clear=True):
            self.assertEqual(session._discover_niri_socket(), "/x/niri.sock")

    def test_nothing_found(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.dict(os.environ, {"XDG_RUNTIME_DIR": tmp}, clear=True):
                self.assertIsNone(session._discover_niri_socket())
                self.assertNotIn("NIRI_SOCKET", os.environ)


if __name__ == "__main__":
    unittest.main()
