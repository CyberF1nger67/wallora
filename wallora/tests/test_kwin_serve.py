"""The KWin bridge thread must always signal readiness, whatever the D-Bus setup raises.

Regression: a narrowed except let a TypeError escape before _ready was set, so start()
waited 3 s and turned window detection off, and fullscreen wallpapers were never unloaded.
"""

import types
import unittest
from unittest import mock

from wallora import kwin_bridge


def fake_dbus(error: Exception):
    """A stand-in for the dbus module whose main-loop setup fails with *error*."""
    return types.SimpleNamespace(
        mainloop=types.SimpleNamespace(
            glib=types.SimpleNamespace(DBusGMainLoop=mock.Mock(side_effect=error))
        ),
        exceptions=types.SimpleNamespace(DBusException=type("DBusException", (Exception,), {})),
    )


class KWinServeTest(unittest.TestCase):
    def test_unexpected_error_still_sets_ready_and_reason(self):
        bridge = kwin_bridge.KWinBridge()
        with mock.patch.object(kwin_bridge, "dbus", fake_dbus(TypeError("bad arg")), create=True):
            bridge._serve()  # must return, not raise
        self.assertTrue(bridge._ready.is_set())
        self.assertIn("bad arg", bridge._error)

    def test_start_reports_failure_quickly_instead_of_timing_out(self):
        bridge = kwin_bridge.KWinBridge()
        with mock.patch.object(kwin_bridge, "dbus", fake_dbus(TypeError("bad arg")), create=True), \
             mock.patch.object(kwin_bridge.KWinBridge, "available", staticmethod(lambda: True)), \
             mock.patch.object(kwin_bridge, "script_path", lambda: __import__("pathlib").Path("/tmp/wallora-test-kwin.js")):
            self.assertFalse(bridge.start())
        self.assertIn("bad arg", bridge._error)


if __name__ == "__main__":
    unittest.main()
