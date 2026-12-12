"""An item counts as installed for the store only when its files are there."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from wallora import steam, workshop_store


class StoreInstalledTest(unittest.TestCase):
    def test_folder_without_project_json_is_not_installed_yet(self):
        with tempfile.TemporaryDirectory() as tmp:
            content = Path(tmp) / "content"
            ready = content / "100"
            partial = content / "200"  # Steam has created the folder but not written the files
            ready.mkdir(parents=True)
            partial.mkdir()
            (ready / "project.json").write_text(json.dumps({"title": "Rain"}), encoding="utf-8")
            state = steam.SteamState(installed={"100": ready, "200": partial}, workshop_dirs=[content])
            with mock.patch.object(steam, "discover", return_value=state):
                self.assertEqual(workshop_store.installed_item_ids(), {"100"})

            (partial / "project.json").write_text(json.dumps({"title": "Snow"}), encoding="utf-8")
            with mock.patch.object(steam, "discover", return_value=state):
                self.assertEqual(workshop_store.installed_item_ids(), {"100", "200"})

    def test_discovery_failure_gives_an_empty_set(self):
        with mock.patch.object(steam, "discover", side_effect=RuntimeError("steam unreadable")):
            self.assertEqual(workshop_store.installed_item_ids(), set())


if __name__ == "__main__":
    unittest.main()
