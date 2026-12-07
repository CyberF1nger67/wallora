"""KWin window detection on Plasma: script output, snapshot mapping and daemon wiring."""

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from wpe_linux import foreground, kwin_bridge
from wpe_linux.daemon import Daemon
from wpe_linux.fullscreen import WindowWatcher
from wpe_linux.engine import Session

KDE = Session(session_type="wayland", desktop="KDE", wayland=True, x11=False, display=None)
NIRI = Session(session_type="wayland", desktop="niri", wayland=True, x11=False, display=None)


class SnapshotOwnershipTests(unittest.TestCase):
    def test_clear_removes_only_the_bridges_own_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(foreground.paths, "runtime_dir", return_value=Path(tmp)):
                foreground.write_state({"source": "other", "outputs": {}})
                foreground.clear_state("kwin")
                self.assertIsNotNone(foreground.read_raw_state())
                foreground.clear_state("other")
                self.assertIsNone(foreground.read_raw_state())


class SnapshotMappingTests(unittest.TestCase):
    def test_outputs_map_to_levels_for_known_displays_only(self):
        snap = {"outputs": {"DP-1": "maximized", "HDMI-A-1": "fullscreen", "GONE": "normal"}}
        levels = kwin_bridge.levels_from_snapshot(snap, ["DP-1", "HDMI-A-1", "DP-2"])
        self.assertEqual(levels, {"DP-1": "maximized", "HDMI-A-1": "fullscreen", "DP-2": "none"})

    def test_unknown_level_values_are_ignored(self):
        snap = {"outputs": {"DP-1": "bogus"}}
        self.assertEqual(kwin_bridge.levels_from_snapshot(snap, ["DP-1"]), {"DP-1": "none"})

    def test_missing_outputs_means_no_windows(self):
        self.assertEqual(kwin_bridge.levels_from_snapshot({}, ["DP-1"]), {"DP-1": "none"})
        self.assertEqual(kwin_bridge.levels_from_snapshot(None, ["DP-1"]), {"DP-1": "none"})

    def test_window_levels_reads_snapshot_written_by_bridge(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(foreground.paths, "runtime_dir", return_value=Path(tmp)):
                self.assertIsNone(kwin_bridge.window_levels(["DP-1"]))
                foreground.write_state({"source": "kwin", "outputs": {"DP-1": "fullscreen"}})
                self.assertEqual(kwin_bridge.window_levels(["DP-1"]), {"DP-1": "fullscreen"})

    def test_snapshot_from_other_helper_is_not_used(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(foreground.paths, "runtime_dir", return_value=Path(tmp)):
                foreground.write_state({"source": "gnome-extension", "outputs": {"DP-1": "fullscreen"}})
                self.assertIsNone(kwin_bridge.window_levels(["DP-1"]))


@unittest.skipUnless(shutil.which("node"), "needs node to run the KWin script")
class KWinScriptTests(unittest.TestCase):
    """Runs the real KWin script against a mocked workspace."""

    JS = r"""
const code = require("fs").readFileSync(process.argv[2], "utf8");
function sig() { const l = []; return { connect(f) { l.push(f); }, emit() { l.forEach(f => f()); } }; }
function win(o) {
  const w = Object.assign({ normalWindow: true, minimized: false, resourceClass: "app",
    output: { name: "DP-1" }, fullScreen: false, maximized: false,
    onCurrentDesktop: true, onAllDesktops: false }, o);
  for (const s of ["minimizedChanged","fullScreenChanged","maximizedChanged","outputChanged","desktopsChanged"]) w[s] = sig();
  return w;
}
const wins = [
  win({ resourceClass: "firefox", output: { name: "DP-1" }, maximized: true }),
  win({ resourceClass: "mpv", output: { name: "HDMI-A-1" }, fullScreen: true }),
  win({ resourceClass: "kate", output: { name: "HDMI-A-1" } }),
  win({ resourceClass: "other", output: { name: "DP-2" }, onCurrentDesktop: false }),
  win({ resourceClass: "wallpaperengine", output: { name: "DP-1" }, fullScreen: true }),
  win({ resourceClass: "min", output: { name: "DP-2" }, minimized: true }),
];
const ws = { activeWindow: wins[0], stackingOrder: wins,
  windowActivated: sig(), windowAdded: sig(), windowRemoved: sig() };
const reports = [];
const context = { workspace: ws, callDBus: (...a) => reports.push(JSON.parse(a[4])),
  Date, JSON, String, Number };
require("vm").createContext(context);
require("vm").runInContext(code, context);
const first = reports[reports.length - 1];
wins[0].fullScreen = true; wins[0].fullScreenChanged.emit();
const second = reports[reports.length - 1];
console.log(JSON.stringify({ first: first.outputs, second: second.outputs, source: first.source }));
"""

    def _run(self):
        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp) / "kwin.js"
            script.write_text(kwin_bridge._SCRIPT, encoding="utf-8")
            driver = Path(tmp) / "driver.js"
            driver.write_text(self.JS, encoding="utf-8")
            result = subprocess.run(["node", str(driver), str(script)], capture_output=True,
                                    text=True, timeout=20, check=True)
        return json.loads(result.stdout)

    def test_reports_most_visible_window_per_monitor(self):
        out = self._run()
        self.assertEqual(out["first"], {"DP-1": "maximized", "HDMI-A-1": "fullscreen"})
        self.assertEqual(out["source"], "kwin")

    def test_fullscreen_signal_triggers_new_report(self):
        out = self._run()
        self.assertEqual(out["second"]["DP-1"], "fullscreen")


class DaemonKDETests(unittest.TestCase):
    def _daemon(self, session, bridge, displays=("DP-1",)):
        daemon = Daemon.__new__(Daemon)
        daemon.displays = [SimpleNamespace(name=name) for name in displays]
        daemon.windows = WindowWatcher(lambda: daemon.config, lambda: daemon.displays, lambda: None)
        daemon.windows._kwin = bridge
        daemon.windows._niri_watch = None
        return daemon

    def test_kde_uses_bridge_levels_not_gnome_service(self):
        bridge = SimpleNamespace(running=True)
        daemon = self._daemon(KDE, bridge)
        with mock.patch("wpe_linux.fullscreen.engine_mod.detect_session", return_value=KDE), \
             mock.patch("wpe_linux.fullscreen.run_text", side_effect=AssertionError("gdbus must not be used")), \
             mock.patch("wpe_linux.kwin_bridge.window_levels", return_value={"DP-1": "fullscreen"}):
            self.assertEqual(daemon.windows.query_windows(), {"DP-1": "fullscreen"})

    def test_kde_without_running_bridge_reports_unknown(self):
        daemon = self._daemon(KDE, None)
        with mock.patch("wpe_linux.fullscreen.engine_mod.detect_session", return_value=KDE):
            self.assertIsNone(daemon.windows.query_windows())

    def test_fullscreen_on_kde_pauses_or_unloads_the_monitor(self):
        daemon = self._daemon(KDE, SimpleNamespace(running=True))
        settings = {"pause_on_fullscreen": True, "fullscreen_action": "unload", "pause_on_window": "none"}
        daemon.config = SimpleNamespace(
            engine={"fullscreen_check": "", "pause_on_window": "none"},
            effective=lambda name: settings,
            assignment=lambda name: "wallpaper",
        )
        daemon.windows.levels = {}
        with mock.patch("wpe_linux.fullscreen.engine_mod.detect_session", return_value=KDE), \
             mock.patch("wpe_linux.kwin_bridge.window_levels", return_value={"DP-1": "fullscreen"}):
            changed = daemon.windows.refresh()
        self.assertTrue(changed)
        self.assertEqual(daemon.windows.levels, {"DP-1": "fullscreen"})
        self.assertEqual(WindowWatcher.level_action(settings, daemon.windows.levels["DP-1"]), "unload")


if __name__ == "__main__":
    unittest.main()
