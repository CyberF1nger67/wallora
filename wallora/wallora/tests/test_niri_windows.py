import json
import unittest

from wallora.displays import niri_window_levels

WORKSPACES = json.dumps([
    {"id": 1, "idx": 1, "name": None, "output": "DP-1", "is_active": True, "is_focused": True},
    {"id": 2, "idx": 2, "name": None, "output": "DP-1", "is_active": False, "is_focused": False},
    {"id": 3, "idx": 1, "name": None, "output": "HDMI-A-1", "is_active": True, "is_focused": False},
])


class NiriWindowLevelsTests(unittest.TestCase):
    def test_window_on_active_workspace_covers_its_output(self):
        windows = json.dumps([{"id": 10, "workspace_id": 1, "app_id": "firefox", "title": "Web"}])
        result = niri_window_levels(WORKSPACES, windows, ["DP-1", "HDMI-A-1"])
        self.assertEqual(result, {"DP-1": "normal", "HDMI-A-1": "none"})

    def test_window_on_inactive_workspace_is_ignored(self):
        windows = json.dumps([{"id": 11, "workspace_id": 2, "app_id": "kitty", "title": "x"}])
        result = niri_window_levels(WORKSPACES, windows, ["DP-1", "HDMI-A-1"])
        self.assertEqual(result, {"DP-1": "none", "HDMI-A-1": "none"})

    def test_own_engine_window_is_ignored(self):
        windows = json.dumps([{"id": 12, "workspace_id": 1, "app_id": "wallora-x11-helper", "title": ""}])
        result = niri_window_levels(WORKSPACES, windows, ["DP-1", "HDMI-A-1"])
        self.assertEqual(result["DP-1"], "none")

    def test_fullscreen_by_size_and_flag(self):
        outputs = json.dumps({"DP-1": {"logical": {"width": 1920, "height": 1080}}})
        full = json.dumps([{"id": 1, "workspace_id": 1, "app_id": "mpv", "title": "v",
                            "layout": {"window_size": [1920, 1080]}}])
        result = niri_window_levels(WORKSPACES, full, ["DP-1", "HDMI-A-1"], outputs)
        self.assertEqual(result["DP-1"], "fullscreen")
        flagged = json.dumps([{"id": 2, "workspace_id": 1, "app_id": "x", "title": "", "is_fullscreen": True}])
        self.assertEqual(niri_window_levels(WORKSPACES, flagged, ["DP-1", "HDMI-A-1"])["DP-1"], "fullscreen")

    def test_maximised_with_gaps_is_normal_not_fullscreen(self):
        outputs = json.dumps({"DP-1": {"logical": {"width": 1920, "height": 1080}}})
        gapped = json.dumps([{"id": 3, "workspace_id": 1, "app_id": "foot", "title": "",
                              "layout": {"window_size": [1896, 1056]}}])
        self.assertEqual(niri_window_levels(WORKSPACES, gapped, ["DP-1", "HDMI-A-1"], outputs)["DP-1"], "normal")

    def test_bad_json_yields_no_data(self):
        self.assertEqual(niri_window_levels("not json", "[]", ["DP-1"]), {})


if __name__ == "__main__":
    unittest.main()
