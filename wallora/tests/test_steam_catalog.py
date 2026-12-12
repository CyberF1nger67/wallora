"""Steam library discovery and Workshop catalogue tests."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from wallora import steam
from wallora.catalog import Catalog, WallpaperNotFound, WallpaperNotInstalled


LIBRARY_FOLDERS = """
"libraryfolders"
{
    "0"
    {
        "path" "%(root)s"
        "apps"
        {
            "431960" "123"
        }
    }
}
"""

APPWORKSHOP = """
"AppWorkshop"
{
    "appid" "431960"
    "WorkshopItemsInstalled"
    {
        "100"
        {
            "manifest" "m1"
            "size" "2048"
            "timeupdated" "1700000000"
        }
    }
    "WorkshopItemDetails"
    {
        "100"
        {
            "manifest" "m1"
            "disabled_locally" "0"
        }
        "200"
        {
            "manifest" "m2"
            "disabled_locally" "0"
        }
    }
}
"""

SUBSCRIPTIONS = """
"subscribedfiles"
{
    "appid" "431960"
    "0" { "publishedfileid" "100" "disabled_locally" "0" }
    "1" { "publishedfileid" "200" "disabled_locally" "0" }
}
"""


class SteamCatalogTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.library = self.root / "library"
        (self.library / "steamapps/common/wallpaper_engine/assets/shaders").mkdir(parents=True)
        (self.library / "steamapps/common/wallpaper_engine/projects/defaultprojects/builtin").mkdir(parents=True)
        (self.library / "steamapps/common/wallpaper_engine/projects/myprojects/demo").mkdir(parents=True)
        (self.library / "steamapps").mkdir(exist_ok=True)
        (self.library / "steamapps/libraryfolders.vdf").write_text(
            LIBRARY_FOLDERS % {"root": self.library}, encoding="utf-8"
        )
        (self.library / "steamapps/workshop").mkdir(parents=True)
        (self.library / "steamapps/workshop/appworkshop_431960.acf").write_text(
            APPWORKSHOP, encoding="utf-8"
        )
        content = self.library / "steamapps/workshop/content/431960"
        (content / "100").mkdir(parents=True)
        (content / "200").mkdir(parents=True)
        self._project(content / "100", "scene", "Workshop Scene")
        self._project(content / "200", "video", "Workshop Video", main="clip.mp4")
        (content / "200/clip.mp4").write_bytes(b"not a real video")
        self._project(
            self.library / "steamapps/common/wallpaper_engine/projects/defaultprojects/builtin",
            "scene",
            "Built-in Scene",
        )
        self._project(
            self.library / "steamapps/common/wallpaper_engine/projects/myprojects/demo",
            "scene",
            "Demo Scene",
            extra={"workshopid": "999"},
        )
        userdata = self.library / "userdata/1/ugc"
        userdata.mkdir(parents=True)
        (userdata / "431960_subscriptions.vdf").write_text(SUBSCRIPTIONS, encoding="utf-8")

    def tearDown(self) -> None:
        self.temp.cleanup()

    def _project(self, directory: Path, kind: str, title: str, main: str | None = None, extra=None) -> None:
        payload = {
            "type": kind,
            "title": title,
            "file": main or ("scene.pkg" if kind == "scene" else "index.html"),
            "general": {"supportsaudioprocessing": True, "properties": {"speed": {"value": 1}}},
        }
        if extra:
            payload.update(extra)
        (directory / "project.json").write_text(json.dumps(payload), encoding="utf-8")
        if kind == "scene":
            (directory / "scene.pkg").write_bytes(b"PKG")

    def test_discovery(self) -> None:
        state = steam.discover([self.library])
        self.assertIsNotNone(state.engine)
        self.assertEqual(state.engine.root, self.library / "steamapps/common/wallpaper_engine")
        self.assertEqual(set(state.installed), {"100", "200"})
        self.assertEqual(state.subscribed, {"100", "200"})
        self.assertEqual(state.missing, set())
        self.assertEqual(state.accounts, ["1"])

    def test_workshop_items_carry_steam_size(self) -> None:
        catalog = Catalog(steam.discover([self.library]))
        self.assertEqual(catalog.by_ref["workshop:100"].size, 2048)  # from the manifest's "size"

    def test_install_date_is_the_folder_creation_time_when_known(self) -> None:
        from unittest import mock
        content = self.library / "steamapps/workshop/content/431960"
        born = {content / "100": 1600000000.0}
        with mock.patch("wallora.fsdates.birth_times", return_value=born):
            catalog = Catalog(steam.discover([self.library]))
        item = catalog.by_ref["workshop:100"]
        self.assertEqual(item.installed, 1600000000.0)
        self.assertEqual(item.to_dict()["installed"], 1600000000)

    def test_install_date_falls_back_to_steam_update_time(self) -> None:
        from unittest import mock
        with mock.patch("wallora.fsdates.birth_times", return_value={}):
            catalog = Catalog(steam.discover([self.library]))
        # No creation time on this filesystem: Steam's "timeupdated" from the manifest is used.
        self.assertEqual(catalog.by_ref["workshop:100"].installed, 1700000000.0)

    def test_local_projects_are_measured_from_their_files(self) -> None:
        catalog = Catalog(steam.discover([self.library]))
        demo = next(w for w in catalog.entries if w.title == "Demo Scene")
        # project.json plus scene.pkg (3 bytes) are on disk; nothing else is counted.
        self.assertGreater(demo.size, 3)
        self.assertGreater(demo.installed, 0)

    def test_missing_items_are_reported(self) -> None:
        # Subscribe to a third item that Steam has not downloaded yet.
        (self.library / "userdata/1/ugc/431960_subscriptions.vdf").write_text(
            """
            "subscribedfiles"
            {
                "appid" "431960"
                "0" { "publishedfileid" "100" "disabled_locally" "0" }
                "1" { "publishedfileid" "200" "disabled_locally" "0" }
                "2" { "publishedfileid" "300" "disabled_locally" "0" }
            }
            """,
            encoding="utf-8",
        )
        state = steam.discover([self.library])
        self.assertIn("300", state.subscribed)
        self.assertIn("300", state.missing)

    def test_catalog_and_resolution(self) -> None:
        state = steam.discover([self.library])
        catalog = Catalog(state)
        # Two Workshop items and the user's own project; the built-in one is not listed.
        self.assertEqual(len(catalog.entries), 3)
        self.assertNotIn("default", {w.source for w in catalog.entries})
        self.assertNotIn("Built-in Scene", [w.title for w in catalog.entries])
        by_id = catalog.resolve("100")
        self.assertEqual(by_id.title, "Workshop Scene")
        self.assertEqual(by_id.type, "scene")
        self.assertEqual(by_id.ref, "workshop:100")
        self.assertEqual(catalog.resolve("Workshop Video").type, "video")
        with self.assertRaises(WallpaperNotFound):
            catalog.resolve("default:builtin")  # built-in wallpapers are not used
        self.assertIn("100", [w.item_id for w in catalog.list(wallpaper_type="scene")])
        self.assertEqual(len(catalog.list(wallpaper_type="scene")), 2)
        with self.assertRaises(WallpaperNotFound):
            catalog.resolve("does not exist")

    def test_subscribed_but_missing(self) -> None:
        state = steam.discover([self.library])
        state.subscribed.add("555")
        state.items["555"] = steam.WorkshopItem("431960", "555", None, subscribed=True, installed=False)
        catalog = Catalog(state)
        with self.assertRaises(WallpaperNotInstalled) as context:
            catalog.resolve("555")
        self.assertIn("not downloaded", str(context.exception))


if __name__ == "__main__":
    unittest.main()
