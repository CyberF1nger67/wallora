"""A fullscreen window must be recognised even when the event stream sends no output sizes."""

import unittest
from unittest import mock

from wpe_linux.niri_stream import NiriWatcher


class MissingOutputSizeTests(unittest.TestCase):
    def test_fullscreen_detected_when_stream_has_no_outputs(self):
        watcher = NiriWatcher(on_change=None, socket_path="/nonexistent")
        watcher.handle_event({"WorkspacesChanged": {"workspaces": [
            {"id": 1, "idx": 1, "output": "HDMI-A-1", "is_active": True},
        ]}})
        watcher.handle_event({"WindowsChanged": {"windows": [
            {"id": 7, "workspace_id": 1, "app_id": "mpv", "title": "video",
             "layout": {"window_size": [1920, 1080]}},
        ]}})
        outputs = {"HDMI-A-1": {"logical": {"width": 1920, "height": 1080}}}
        with mock.patch.object(NiriWatcher, "_fetch_outputs", return_value=outputs):
            self.assertEqual(watcher.levels(["HDMI-A-1"]), {"HDMI-A-1": "fullscreen"})

    def test_stream_outputs_are_used_without_asking_niri(self):
        watcher = NiriWatcher(on_change=None, socket_path="/nonexistent")
        watcher.handle_event({"OutputsChanged": {"outputs": {"HDMI-A-1": {"logical": {"width": 1920, "height": 1080}}}}})
        with mock.patch.object(NiriWatcher, "_fetch_outputs") as fetch:
            watcher.levels(["HDMI-A-1"])
            fetch.assert_not_called()


if __name__ == "__main__":
    unittest.main()
