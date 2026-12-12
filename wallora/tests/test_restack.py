"""Renderer restacking: desktop-shell detection, sleep detection, and the daemon's remap."""

from __future__ import annotations

import tempfile
import types
import unittest
from pathlib import Path

from wallora import restack
from wallora.daemon import Daemon


class ShellPidsTest(unittest.TestCase):
    def _proc(self, root: Path, pid: str, comm: str | None) -> None:
        entry = root / pid
        entry.mkdir()
        if comm is not None:
            (entry / "comm").write_text(comm + "\n", encoding="utf-8")

    def test_finds_only_desktop_shell_processes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._proc(root, "100", "quickshell")
            self._proc(root, "200", "bash")
            self._proc(root, "300", "plasmashell")
            self._proc(root, "400", "dms")
            self._proc(root, "500", None)  # exited between listing and reading
            (root / "self").mkdir()        # not a pid
            self.assertEqual(restack.shell_pids(root), frozenset({100, 300, 400}))

    def test_missing_proc_is_empty(self):
        self.assertEqual(restack.shell_pids(Path("/definitely/not/here")), frozenset())


class SleepDetectionTest(unittest.TestCase):
    def test_normal_tick_is_not_a_sleep(self):
        self.assertFalse(restack.slept_between(1000.0, 50.0, 1001.0, 51.0))

    def test_wall_clock_far_ahead_of_monotonic_is_a_sleep(self):
        # 10 minutes of wall time passed but only one second of monotonic time.
        self.assertTrue(restack.slept_between(1000.0, 50.0, 1600.0, 51.0))

    def test_small_clock_adjustment_is_not_a_sleep(self):
        self.assertFalse(restack.slept_between(1000.0, 50.0, 1005.0, 51.0))


class RemapRenderersTest(unittest.TestCase):
    """remap_renderers only touches processes, retirement and reconcile, so a stand-in is enough."""

    def _fake_daemon(self):
        retired, reconciled = [], []

        class Retirement:
            def _retire(self, process):
                retired.append(process)

        fake = types.SimpleNamespace(
            processes={"DP-1": "renderer-1", "DP-2": "renderer-2"},
            retirement=Retirement(),
            reconcile=lambda reason="": reconciled.append(reason),
        )
        return fake, retired, reconciled

    def test_every_renderer_is_retired_and_then_reconciled(self):
        fake, retired, reconciled = self._fake_daemon()
        Daemon.remap_renderers(fake, "screen unlocked")
        self.assertEqual(sorted(retired), ["renderer-1", "renderer-2"])
        self.assertEqual(fake.processes, {})
        self.assertEqual(reconciled, ["screen unlocked"])

    def test_remap_without_renderers_still_reconciles(self):
        fake, retired, reconciled = self._fake_daemon()
        fake.processes = {}
        Daemon.remap_renderers(fake, "desktop shell started")
        self.assertEqual(retired, [])
        self.assertEqual(reconciled, ["desktop shell started"])


if __name__ == "__main__":
    unittest.main()
