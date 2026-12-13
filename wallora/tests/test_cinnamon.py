import unittest
from types import SimpleNamespace
from unittest import mock

from wallora import engine, session
from wallora.errors import EngineError
from wallora.fullscreen import WindowWatcher
from wallora.session import Session


def cinnamon_wayland(x11=True):
    return Session(
        session_type="wayland",
        desktop="X-Cinnamon",
        wayland=True,
        x11=x11,
        display=":0" if x11 else None,
    )


class CinnamonDetectionTests(unittest.TestCase):
    def test_desktop_name_is_detected(self):
        self.assertTrue(cinnamon_wayland().is_cinnamon)
        self.assertFalse(Session("wayland", "GNOME", True, True, ":0").is_cinnamon)
        self.assertFalse(Session("wayland", "KDE", True, True, ":0").is_cinnamon)

    def test_cinnamon_is_not_gnome_or_kde(self):
        session_info = cinnamon_wayland()
        self.assertFalse(session_info.is_gnome)
        self.assertFalse(session_info.is_kde)
        self.assertFalse(session_info.is_niri)


class CinnamonBackendTests(unittest.TestCase):
    def test_uses_xwayland_desktop_window_even_without_protocol_info(self):
        with mock.patch.object(session, "wayland_protocols", return_value=set()):
            self.assertEqual(engine.choose_backend(cinnamon_wayland()), engine.BACKEND_X11_DESKTOP)

    def test_uses_xwayland_desktop_window_even_if_layer_shell_is_advertised(self):
        protocols = {"zwlr_layer_shell_v1"}
        with mock.patch.object(session, "wayland_protocols", return_value=protocols):
            self.assertEqual(engine.choose_backend(cinnamon_wayland()), engine.BACKEND_X11_DESKTOP)

    def test_fails_clearly_without_xwayland(self):
        with mock.patch.object(session, "wayland_protocols", return_value=set()):
            with self.assertRaises(EngineError):
                engine.choose_backend(cinnamon_wayland(x11=False))


class CinnamonWindowStateTests(unittest.TestCase):
    """Cinnamon exports the same org.wallora.Windows service as the GNOME extension."""

    def _displays(self):
        return [SimpleNamespace(name="DP-1", x=0, y=0)]

    def test_fullscreen_level_is_read_from_the_extension(self):
        watcher = WindowWatcher(config=None, displays=self._displays, on_niri_event=lambda: None)
        out = "('[{\"x\": 0, \"y\": 0, \"width\": 1920, \"height\": 1080, \"level\": \"fullscreen\"}]',)"
        with mock.patch.object(session, "wayland_protocols", return_value=set()), \
             mock.patch("wallora.fullscreen.engine_mod.detect_session", return_value=cinnamon_wayland()), \
             mock.patch("wallora.fullscreen.run_text", return_value=out) as run:
            levels = watcher.query_windows()
        self.assertEqual(levels, {"DP-1": "fullscreen"})
        self.assertIn("org.wallora.Windows.GetState", run.call_args.args[0])


if __name__ == "__main__":
    unittest.main()
