import unittest

from wallora.niri_stream import NiriWatcher

OUTPUTS = {"DP-1": {"logical": {"width": 1920, "height": 1080}}}


def ws(wid, output, active):
    return {"id": wid, "idx": 1, "output": output, "is_active": active}


class NiriWatcherTests(unittest.TestCase):
    def _watcher(self):
        calls = []
        watcher = NiriWatcher(on_change=lambda: calls.append(1), socket_path=None)
        return watcher, calls

    def test_not_ready_until_initial_state(self):
        watcher, _ = self._watcher()
        self.assertFalse(watcher.ready)
        watcher.handle_event({"WorkspacesChanged": {"workspaces": [ws(1, "DP-1", True)]}})
        self.assertFalse(watcher.ready)

    def test_window_on_active_workspace_is_normal(self):
        watcher, _ = self._watcher()
        watcher._connected = True
        watcher.handle_event({"WorkspacesChanged": {"workspaces": [ws(1, "DP-1", True)]}})
        watcher.handle_event({"WindowsChanged": {"windows": []}})
        watcher.handle_event({"WindowOpenedOrChanged": {"window": {"id": 5, "workspace_id": 1,
                                                                   "app_id": "foot", "title": ""}}})
        self.assertTrue(watcher.ready)
        self.assertEqual(watcher.levels(["DP-1"]), {"DP-1": "normal"})

    def test_closing_window_clears_level(self):
        watcher, _ = self._watcher()
        watcher._connected = True
        watcher.handle_event({"WorkspacesChanged": {"workspaces": [ws(1, "DP-1", True)]}})
        watcher.handle_event({"WindowsChanged": {"windows": [{"id": 5, "workspace_id": 1, "title": "x"}]}})
        watcher.handle_event({"WindowClosed": {"id": 5}})
        self.assertEqual(watcher.levels(["DP-1"]), {"DP-1": "none"})

    def test_layout_change_turns_window_fullscreen(self):
        watcher, _ = self._watcher()
        watcher._connected = True
        watcher.handle_event({"WorkspacesChanged": {"workspaces": [ws(1, "DP-1", True)]}})
        watcher.handle_event({"OutputsChanged": {"outputs": OUTPUTS}})
        watcher.handle_event({"WindowsChanged": {"windows": [
            {"id": 7, "workspace_id": 1, "title": "mpv", "layout": {"window_size": [1896, 1056]}}]}})
        self.assertEqual(watcher.levels(["DP-1"]), {"DP-1": "normal"})
        watcher.handle_event({"WindowLayoutsChanged": {"changes": [[7, {"window_size": [1920, 1080]}]]}})
        self.assertEqual(watcher.levels(["DP-1"]), {"DP-1": "fullscreen"})

    def test_workspace_switch_moves_active_flag(self):
        watcher, _ = self._watcher()
        watcher._connected = True
        watcher.handle_event({"WorkspacesChanged": {"workspaces": [
            ws(1, "DP-1", True), ws(2, "DP-1", False)]}})
        watcher.handle_event({"WindowsChanged": {"windows": [{"id": 9, "workspace_id": 2, "title": "x"}]}})
        self.assertEqual(watcher.levels(["DP-1"]), {"DP-1": "none"})
        watcher.handle_event({"WorkspaceActivated": {"id": 2, "focused": True}})
        self.assertEqual(watcher.levels(["DP-1"]), {"DP-1": "normal"})

    def test_own_wallpaper_window_ignored(self):
        watcher, _ = self._watcher()
        watcher._connected = True
        watcher.handle_event({"WorkspacesChanged": {"workspaces": [ws(1, "DP-1", True)]}})
        watcher.handle_event({"WindowsChanged": {"windows": [
            {"id": 3, "workspace_id": 1, "app_id": "wallora-x11-helper", "title": ""}]}})
        self.assertEqual(watcher.levels(["DP-1"]), {"DP-1": "none"})

    def test_changes_call_callback_and_unknown_events_do_not(self):
        watcher, calls = self._watcher()
        watcher.handle_event({"KeyboardLayoutsChanged": {}})
        self.assertEqual(calls, [])
        watcher.handle_event({"WorkspacesChanged": {"workspaces": []}})
        self.assertEqual(len(calls), 1)

    def test_start_without_socket_does_nothing(self):
        watcher = NiriWatcher(socket_path="")
        self.assertFalse(watcher.start())


if __name__ == "__main__":
    unittest.main()
