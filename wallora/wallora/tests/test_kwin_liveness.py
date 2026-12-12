"""The KWin bridge notices a dropped script, reloads it, and stops trusting the old snapshot."""

from __future__ import annotations

import subprocess
import types
import unittest
from unittest import mock

from wallora import kwin_bridge


def completed(stdout: str, code: int = 0) -> subprocess.CompletedProcess:
    return subprocess.CompletedProcess(args=[], returncode=code, stdout=stdout, stderr="")


class KWinLivenessTests(unittest.TestCase):
    def setUp(self) -> None:
        self.bridge = kwin_bridge.KWinBridge()
        self.bridge._thread = types.SimpleNamespace(is_alive=lambda: True)
        self.bridge._script_id = 3
        self.bridge._checked_at = float("-inf")
        self.busctl = self._patch(kwin_bridge, "_busctl")
        self.clear_state = self._patch(kwin_bridge.foreground, "clear_state")
        script = mock.Mock()
        script.exists.return_value = True
        self._patch(kwin_bridge, "script_path", return_value=script)

    def _patch(self, target, name, **kwargs):
        patcher = mock.patch.object(target, name, **kwargs)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def test_dropped_script_is_loaded_again_and_old_snapshot_is_dropped(self) -> None:
        def fake_busctl(*args):
            if "isScriptLoaded" in args:
                return completed("b false\n")
            if "loadScript" in args:
                return completed("i 9\n")
            return completed("")
        self.busctl.side_effect = fake_busctl
        self.bridge.check_alive()
        self.assertEqual(self.bridge._script_id, 9)
        self.assertTrue(self.bridge.running)
        self.clear_state.assert_called_once_with("kwin")

    def test_still_loaded_script_is_left_alone(self) -> None:
        self.busctl.return_value = completed("b true\n")
        self.bridge.check_alive()
        self.assertEqual(self.bridge._script_id, 3)
        self.clear_state.assert_not_called()
        self.assertEqual(self.busctl.call_count, 1)

    def test_unanswered_kwin_keeps_the_current_state(self) -> None:
        self.busctl.return_value = None
        self.bridge.check_alive()
        self.assertEqual(self.bridge._script_id, 3)
        self.clear_state.assert_not_called()

    def test_checks_are_throttled(self) -> None:
        self.busctl.return_value = completed("b true\n")
        self.bridge.check_alive()
        self.bridge.check_alive()
        self.assertEqual(self.busctl.call_count, 1)

    def test_nothing_happens_before_the_bridge_started(self) -> None:
        self.bridge._thread = None
        self.bridge._script_id = None
        self.bridge.check_alive()
        self.busctl.assert_not_called()

    def test_missing_script_stays_unused_when_reload_fails(self) -> None:
        self.busctl.side_effect = lambda *args: completed("b false\n") if "isScriptLoaded" in args else None
        with mock.patch.object(kwin_bridge, "_load_script", return_value=None):
            self.bridge.check_alive()
        self.assertFalse(self.bridge.running)


if __name__ == "__main__":
    unittest.main()
