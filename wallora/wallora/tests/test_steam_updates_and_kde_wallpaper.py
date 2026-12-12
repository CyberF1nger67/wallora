"""Workshop updates must not drop wallpapers; Plasma's wallpaper follows wpe's use of it."""

from __future__ import annotations

import json
import shutil
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from wallora import catalog as catalog_mod
from wallora import steam
from wallora.catalog import Catalog, WallpaperNotFound
from wallora.daemon import Daemon
from wallora.engine import EngineError


def make_project(root: Path, item_id: str, title: str) -> Path:
    folder = root / item_id
    folder.mkdir(parents=True)
    (folder / "project.json").write_text(json.dumps({"title": title, "type": "video", "file": "a.mp4"}))
    (folder / "a.mp4").write_bytes(b"x")
    return folder


class StickyWorkshopTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.folder = make_project(self.root, "100", "Rain")
        self.state = steam.SteamState(installed={"100": self.folder}, subscribed={"100"})
        self.catalog = Catalog(self.state)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _steam_while_updating(self, subscribed=frozenset({"100"})) -> steam.SteamState:
        """Steam has removed the folder for a moment, but the subscription is still there."""
        return steam.SteamState(installed={}, subscribed=set(subscribed))

    def test_item_stays_listed_while_its_folder_is_being_rewritten(self):
        self.catalog.refresh(self._steam_while_updating())
        entry = self.catalog.resolve("workshop:100")
        self.assertEqual(entry.title, "Rain")
        self.assertTrue(self.catalog.is_updating("workshop:100"))

    def test_item_is_back_to_normal_when_files_return(self):
        self.catalog.refresh(self._steam_while_updating())
        self.catalog.refresh(self.state)
        self.assertFalse(self.catalog.is_updating("workshop:100"))

    def test_unsubscribed_item_is_dropped_for_real(self):
        self.catalog.refresh(self._steam_while_updating(subscribed=set()))
        with self.assertRaises(WallpaperNotFound):
            self.catalog.resolve("workshop:100")

    def test_forgotten_item_is_not_kept(self):
        self.catalog.forget("100")
        self.catalog.refresh(self._steam_while_updating())
        self.assertNotIn("workshop:100", self.catalog.by_ref)
        self.assertFalse(self.catalog.is_updating("workshop:100"))

    def test_long_missing_item_expires(self):
        self.catalog.refresh(self._steam_while_updating())
        real = catalog_mod.time.monotonic
        with mock.patch.object(catalog_mod.time, "monotonic", return_value=real() + catalog_mod.STICKY_SECONDS + 1):
            self.catalog.refresh(self._steam_while_updating())
        self.assertNotIn("workshop:100", self.catalog.by_ref)


class RenderersSurviveUpdatesTests(unittest.TestCase):
    def test_running_renderer_is_kept_while_steam_rewrites_the_item(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = make_project(root, "100", "Rain")
            catalog = Catalog(steam.SteamState(installed={"100": folder}, subscribed={"100"}))
            # Steam takes the folder away while it rewrites the item.
            shutil.rmtree(folder)
            catalog.refresh(steam.SteamState(installed={}, subscribed={"100"}))
            self.assertTrue(catalog.is_updating("workshop:100"))

            daemon = Daemon.__new__(Daemon)

            daemon.wire_services()
            daemon.lock = threading.RLock()
            daemon.catalog = catalog
            daemon.steam = steam.SteamState(installed={}, subscribed={"100"})
            daemon.displays = [SimpleNamespace(name="DP-1")]
            process = mock.Mock()
            process.spec.fingerprint = "old"
            daemon.processes = {"DP-1": process}
            daemon.specs = {}
            daemon.errors = {}
            daemon.config = SimpleNamespace(
                data={"enabled": True},
                engine={},
                assignment=lambda name: "workshop:100",
                effective=lambda name: {},
            )
            daemon.scanner._refresh_steam = lambda *a, **k: False
            daemon.scanner._refresh_displays = lambda *a, **k: False
            daemon._sweep_strays = lambda *a, **k: None
            daemon.power = SimpleNamespace(update_battery=lambda: None, battery_limited=False)
            daemon.windows = SimpleNamespace(levels={})
            daemon._system_paused = lambda: False

            def build_spec(wallpaper, *args, **kwargs):
                if not wallpaper.path.is_dir():
                    raise EngineError(f"Wallpaper directory disappeared: {wallpaper.path}")
                raise AssertionError("not expected in this test")

            with mock.patch("wallora.daemon.engine_mod.build_spec", side_effect=build_spec):
                daemon.reconcile("test update")

            process.stop.assert_not_called()
            self.assertIn("DP-1", daemon.processes)
            self.assertIs(daemon.processes["DP-1"], process)


class KDEPlasmaWallpaperTests(unittest.TestCase):
    def _daemon(self, kde_icons=False, assigned=True):
        daemon = Daemon.__new__(Daemon)
        daemon.wire_services()
        daemon.config = SimpleNamespace(
            engine={"kde_icons": kde_icons},
            data={},
            save=mock.Mock(),
            displays={"DP-1": {"assignment": "workshop:100"}} if assigned else {},
            assignment=lambda name: "workshop:100" if assigned else None,
        )
        daemon._kde_icons_retry_at = 0.0
        daemon.reconcile = mock.Mock()
        return daemon

    def _run(self, daemon, is_kde=True):
        session = SimpleNamespace(is_kde=is_kde)
        with mock.patch("wallora.daemon.engine_mod.detect_session", return_value=session):
            daemon._ensure_kde_icons()

    def test_plasma_wallpaper_is_hidden_when_wpe_shows_a_wallpaper(self):
        daemon = self._daemon(kde_icons=False, assigned=True)
        with mock.patch.object(daemon, "_apply_kde_icons", return_value=None) as apply:
            self._run(daemon)
        apply.assert_called_once_with(True)

    def test_plasma_wallpaper_is_restored_when_nothing_is_assigned(self):
        daemon = self._daemon(kde_icons=False, assigned=False)
        daemon.config.data["kde_backup"] = {"1": {"plugin": "org.kde.image", "color": ""}}
        with mock.patch.object(daemon, "_apply_kde_icons", return_value=None) as apply:
            self._run(daemon)
        apply.assert_called_once_with(False)

    def test_nothing_to_do_when_state_already_matches(self):
        daemon = self._daemon(kde_icons=False, assigned=True)
        daemon.config.data["kde_backup"] = {}
        with mock.patch.object(daemon, "_apply_kde_icons") as apply:
            self._run(daemon)
        apply.assert_not_called()

    def test_empty_backup_is_remembered_so_it_is_not_retried(self):
        daemon = self._daemon(kde_icons=False, assigned=True)
        with mock.patch("wallora.kde_icons.evaluate", return_value="{}"):
            self._run(daemon)
        self.assertIn("kde_backup", daemon.config.data)
        daemon._kde_icons_retry_at = 0.0
        with mock.patch.object(daemon, "_apply_kde_icons") as apply:
            self._run(daemon)
        apply.assert_not_called()

    def test_plasma_not_running_is_retried_later(self):
        daemon = self._daemon(kde_icons=False, assigned=True)
        with mock.patch.object(daemon, "_apply_kde_icons", return_value="plasmashell is not running") as apply:
            self._run(daemon)
            self._run(daemon)
        self.assertEqual(apply.call_count, 1)

    def test_turning_icons_off_keeps_plasma_hidden_while_wpe_is_assigned(self):
        daemon = self._daemon(kde_icons=True, assigned=True)
        daemon.config.data["kde_backup"] = {}
        with mock.patch.object(daemon, "_apply_kde_icons", return_value=None) as apply:
            daemon._kde_wallpaper_wanted(kde_icons=False)
            wanted = daemon._kde_wallpaper_wanted(kde_icons=False)
        self.assertTrue(wanted)
        apply.assert_not_called()


if __name__ == "__main__":
    unittest.main()
