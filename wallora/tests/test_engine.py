"""Renderer command construction tests."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from wpe_linux import engine
from wpe_linux.catalog import Wallpaper
from wpe_linux.config import Config
from wpe_linux.displays import Display
from wpe_linux.steam import SteamState


def session(wayland=True, x11=True, desktop="KDE") -> engine.Session:
    return engine.Session(
        session_type="wayland" if wayland else "x11",
        desktop=desktop,
        wayland=wayland,
        x11=x11,
        display=":0" if x11 else None,
    )


class EngineSpecTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.binary = self.root / "engine" / "linux-wallpaperengine"
        self.binary.parent.mkdir()
        self.binary.write_bytes(b"#!/bin/sh\n")
        self.binary.chmod(0o755)
        self.assets = self.root / "assets"
        (self.assets / "shaders").mkdir(parents=True)
        self.helper = self.root / "wpe-x11-helper"
        self.helper.write_bytes(b"#!/bin/sh\n")
        self.helper.chmod(0o755)
        self.project = self.root / "project"
        self.project.mkdir()
        self.config = Config(
            self.root / "config.json",
            {"engine": {"binary": str(self.binary), "assets_dir": str(self.assets)}},
        )
        self.display = Display(name="DP-1", x=100, y=50, width=1920, height=1080, primary=True)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def wallpaper(self, kind="scene") -> Wallpaper:
        return Wallpaper(
            ref="workshop:100",
            source="workshop",
            path=self.project,
            title="Test",
            type=kind,
            item_id="100",
        )

    def build(self, settings, session_value, protocols=(), wallpaper=None):
        # choose_backend lives in session.py and calls its own wayland_protocols,
        # so the protocol list has to be patched there as well as on the engine facade.
        with mock.patch.object(engine, "detect_session", return_value=session_value), mock.patch.object(
            engine, "wayland_protocols", return_value=set(protocols)
        ), mock.patch("wpe_linux.session.wayland_protocols", return_value=set(protocols)), mock.patch.object(
            engine.paths, "find_x11_helper", return_value=self.helper
        ):
            return engine.build_spec(
                wallpaper or self.wallpaper(),
                self.display,
                {"backend": "auto", **settings},
                self.config,
                SteamState(),
            )

    def test_layer_shell_kde(self) -> None:
        spec = self.build(
            {
                "fps": 45,
                "muted": True,
                "particles": False,
                "properties": {"schemecolor": "1 0 0"},
            },
            session(desktop="KDE"),
            protocols={"zwlr_layer_shell_v1"},
        )
        self.assertEqual(spec.backend, engine.BACKEND_LAYER)
        self.assertIn("--screen-root", spec.command)
        self.assertEqual(spec.command[spec.command.index("--screen-root") + 1], "DP-1")
        self.assertEqual(spec.command[spec.command.index("--layer") + 1], "bottom")
        self.assertIn("--clamp", spec.command)
        self.assertNotIn("--clamping", spec.command)
        self.assertEqual(spec.command[spec.command.index("--clamp") + 1], "clamp")
        self.assertEqual(spec.command[spec.command.index("--fps") + 1], "45")
        self.assertIn("--silent", spec.command)
        self.assertIn("--disable-particles", spec.command)
        self.assertIn("--no-fullscreen-pause", spec.command)
        self.assertIn("schemecolor=1 0 0", spec.command)
        self.assertIn("--bg", spec.command)
        self.assertEqual(spec.command[-1], str(self.project))
        self.assertIsNone(spec.helper_command)
        self.assertTrue(any("foreign-toplevel" in warning for warning in spec.warnings))

    def test_layer_shell_niri_uses_background(self) -> None:
        spec = self.build({}, session(desktop="niri"), protocols={"zwlr_layer_shell_v1"})
        self.assertEqual(spec.command[spec.command.index("--layer") + 1], "background")

    def test_explicit_layer_override(self) -> None:
        spec = self.build({"layer": "top"}, session(desktop="KDE"), protocols={"zwlr_layer_shell_v1"})
        self.assertEqual(spec.command[spec.command.index("--layer") + 1], "top")

    def test_gnome_xwayland(self) -> None:
        spec = self.build({}, session(desktop="GNOME"), protocols=set())
        self.assertEqual(spec.backend, engine.BACKEND_X11_DESKTOP)
        self.assertEqual(spec.command[spec.command.index("--window") + 1], "100x50x1920x1080")
        self.assertIsNotNone(spec.helper_command)
        self.assertIn("100,50,1920,1080", spec.helper_command)
        self.assertIn("--input-none", spec.helper_command)
        self.assertEqual(spec.env["XDG_SESSION_TYPE"], "x11")
        self.assertNotIn("WAYLAND_DISPLAY", spec.env)
        self.assertEqual(spec.env["DISPLAY"], ":0")

    def test_native_x11(self) -> None:
        spec = self.build({}, session(wayland=False, x11=True, desktop="XFCE"))
        self.assertEqual(spec.backend, engine.BACKEND_X11_ROOT)
        self.assertEqual(spec.command[spec.command.index("--screen-root") + 1], "DP-1")
        self.assertEqual(spec.env["XDG_SESSION_TYPE"], "x11")

    def test_wayland_without_layer_shell_or_xwayland(self) -> None:
        with self.assertRaises(engine.EngineError):
            self.build(
                {},
                session(wayland=True, x11=False, desktop="Sway"),
                protocols={"wl_compositor", "wl_output"},
            )

    def test_unknown_protocols_assume_layer_shell(self) -> None:
        # wayland-info is not installed in this case.  Every supported
        # non-GNOME compositor implements layer-shell, and the X11 fallback is
        # not visible on KWin, so layer-shell is the safer assumption.
        spec = self.build({}, session(desktop="KDE"), protocols=set())
        self.assertEqual(spec.backend, engine.BACKEND_LAYER)

    def test_explicit_backend_alias(self) -> None:
        spec = self.build({"backend": "gnome-xwayland"}, session(desktop="KDE"), protocols=set())
        self.assertEqual(spec.backend, engine.BACKEND_X11_DESKTOP)

    def test_unsupported_type(self) -> None:
        with self.assertRaises(engine.EngineError):
            self.build({}, session(desktop="KDE"), wallpaper=self.wallpaper("application"))

    def test_missing_assets(self) -> None:
        self.config.engine["assets_dir"] = str(self.root / "missing")
        with self.assertRaises(engine.EngineError):
            self.build({}, session(desktop="KDE"))

    def test_web_and_video_are_supported(self) -> None:
        for kind in ("web", "video"):
            spec = self.build({}, session(desktop="KDE"), protocols={"zwlr_layer_shell_v1"}, wallpaper=self.wallpaper(kind))
            self.assertEqual(spec.wallpaper.type, kind)

    def test_volume_and_flags(self) -> None:
        spec = self.build(
            {"volume": 35, "automute": False, "audio_reactive": False, "interactive": False, "parallax": False},
            session(desktop="KDE"),
            protocols={"zwlr_layer_shell_v1"},
        )
        self.assertEqual(spec.command[spec.command.index("--volume") + 1], "35")
        self.assertIn("--noautomute", spec.command)
        self.assertIn("--no-audio-processing", spec.command)
        self.assertIn("--disable-mouse", spec.command)
        self.assertIn("--disable-parallax", spec.command)


if __name__ == "__main__":
    unittest.main()
