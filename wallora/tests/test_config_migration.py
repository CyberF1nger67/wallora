"""Old configs stored the default fullscreen action; it must move to the current default once."""

import json
import tempfile
import unittest
from pathlib import Path

from wpe_linux.config import Config


class FullscreenMigrationTests(unittest.TestCase):
    def _load(self, data):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "config.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        return Config.load(path, create=False)

    def test_version1_pause_is_migrated_to_unload(self):
        config = self._load({"engine": {"fullscreen_action": "pause"}})
        self.assertEqual(config.engine["fullscreen_action"], "unload")
        self.assertEqual(config.data["version"], 2)

    def test_version2_explicit_pause_is_kept(self):
        config = self._load({"version": 2, "engine": {"fullscreen_action": "pause"}})
        self.assertEqual(config.engine["fullscreen_action"], "pause")

    def test_version1_unload_is_kept(self):
        config = self._load({"engine": {"fullscreen_action": "unload"}})
        self.assertEqual(config.engine["fullscreen_action"], "unload")


if __name__ == "__main__":
    unittest.main()
