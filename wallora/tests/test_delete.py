"""Deleting wallpapers: only Workshop items and the user's own projects, never built-ins."""

from __future__ import annotations

import json
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace

from wallora.config import Config
from wallora.daemon import Daemon
from wallora.engine import EngineError


class DeleteWallpaperTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        root = Path(self._tmp.name)
        self.workshop = root / "content" / "431960"
        self.projects = root / "projects" / "myprojects"
        self.builtin = root / "projects" / "defaultprojects"
        for base in (self.workshop, self.projects, self.builtin):
            base.mkdir(parents=True)
        self.entries: dict[str, SimpleNamespace] = {}
        self._add("workshop:111", "workshop", self.workshop / "111", "Item", "111")
        self._add("local:mine", "local", self.projects / "mine", "Mine", None)
        self._add("default:razer", "default", self.builtin / "razer", "Razer", None)
        self.daemon = Daemon.__new__(Daemon)
        self.daemon.wire_services()
        self.daemon.config = Config(root / "config.json")
        self.daemon.steam = SimpleNamespace(
            workshop_dirs=[self.workshop],
            engine=SimpleNamespace(user_projects=self.projects),
        )
        self.forgotten: list[str] = []
        self.daemon.catalog = SimpleNamespace(
            resolve=lambda ref: self.entries[ref],
            refresh=lambda steam: None,
            forget=lambda item_id: self.forgotten.append(item_id),
        )
        self.daemon.displays = []
        self.daemon.processes = {}
        self.daemon.specs = {}
        self.daemon.errors = {}
        self.daemon.lock = threading.RLock()
        self.daemon.reconcile = lambda reason="": None

    def tearDown(self):
        self._tmp.cleanup()

    def _add(self, ref, source, folder, title, item_id):
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "project.json").write_text(json.dumps({"title": title}), encoding="utf-8")
        self.entries[ref] = SimpleNamespace(
            ref=ref, source=source, title=title, item_id=item_id, project_dir=folder, path=folder
        )

    def test_dry_run_changes_nothing(self):
        plan = self.daemon.library.delete_wallpaper("workshop:111", confirm=False)
        self.assertFalse(plan["deleted"])
        self.assertTrue((self.workshop / "111" / "project.json").is_file())
        self.assertIn("steam://url/CommunityFilePage/111", plan["steam_note"])

    def test_confirm_deletes_folder_and_clears_display(self):
        self.daemon.config.set_assignment("DP-1", "workshop:111")
        result = self.daemon.library.delete_wallpaper("workshop:111", confirm=True)
        self.assertTrue(result["deleted"])
        self.assertFalse((self.workshop / "111").exists())
        self.assertIsNone(self.daemon.config.assignment("DP-1"))

    def test_own_project_can_be_deleted(self):
        result = self.daemon.library.delete_wallpaper("local:mine", confirm=True)
        self.assertTrue(result["deleted"])
        self.assertFalse((self.projects / "mine").exists())

    def test_builtin_wallpaper_is_refused(self):
        with self.assertRaises(EngineError):
            self.daemon.library.delete_wallpaper("default:razer", confirm=True)
        self.assertTrue((self.builtin / "razer" / "project.json").is_file())

    def test_folder_outside_allowed_roots_is_refused(self):
        outside = Path(self._tmp.name) / "elsewhere"
        self._add("workshop:evil", "workshop", outside, "Evil", "999")
        with self.assertRaises(EngineError):
            self.daemon.library.delete_wallpaper("workshop:evil", confirm=True)
        self.assertTrue((outside / "project.json").is_file())

    def test_folder_without_project_file_is_refused(self):
        folder = self.workshop / "222"
        folder.mkdir()
        self.entries["workshop:222"] = SimpleNamespace(
            ref="workshop:222", source="workshop", title="x", item_id="222",
            project_dir=folder, path=folder)
        with self.assertRaises(EngineError):
            self.daemon.library.delete_wallpaper("workshop:222", confirm=True)
        self.assertTrue(folder.is_dir())


if __name__ == "__main__":
    unittest.main()
