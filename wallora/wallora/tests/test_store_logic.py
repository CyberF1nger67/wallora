"""Store logic shared by the Tk and GTK windows (no UI needed)."""

import unittest
from unittest import mock

from wallora import workshop_store as store


class BuildFiltersTests(unittest.TestCase):
    def test_any_type_and_all_time_mean_no_restriction(self):
        result = store.build_filters("any", [], "all", False)
        self.assertEqual(result, {"type_tag": None, "genres": [], "exclude_mature": False, "days": None})

    def test_type_and_period_map_to_query_values(self):
        result = store.build_filters("scene", ["Nature"], "week", True)
        self.assertEqual(result["type_tag"], "Scene")
        self.assertEqual(result["days"], 7)
        self.assertEqual(result["genres"], ["Nature"])
        self.assertTrue(result["exclude_mature"])

    def test_unknown_keys_fall_back_to_no_restriction(self):
        result = store.build_filters("bogus", (), "bogus", None)
        self.assertIsNone(result["type_tag"])
        self.assertIsNone(result["days"])
        self.assertFalse(result["exclude_mature"])

    def test_genres_are_copied_to_a_list(self):
        genres = ("Nature", "Space")
        self.assertEqual(store.build_filters("any", genres, "all", False)["genres"], ["Nature", "Space"])


class MessagesTests(unittest.TestCase):
    def test_missing_key_messages_are_stable(self):
        self.assertEqual(store.NEED_KEY_TITLE, "Нужен ключ Steam Web API")
        self.assertIn("steamcommunity.com/dev/apikey", store.NEED_KEY_HINT)
        self.assertIn("Без ключа Steam Web API", store.NEED_KEY_STATUS)


class InstalledIdsTests(unittest.TestCase):
    def test_returns_installed_ids(self):
        import json
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmp:
            folders = {}
            for item_id in ("1", "2", "3"):
                folder = Path(tmp) / item_id
                folder.mkdir()
                if item_id != "3":  # 3 is still being written: no project.json yet
                    (folder / "project.json").write_text(json.dumps({"title": item_id}), encoding="utf-8")
                folders[item_id] = folder
            fake = mock.Mock(installed=folders)
            with mock.patch("wallora.steam.discover", return_value=fake):
                self.assertEqual(store.installed_item_ids(), {"1", "2"})

    def test_error_gives_empty_set(self):
        with mock.patch("wallora.steam.discover", side_effect=OSError("no steam")):
            self.assertEqual(store.installed_item_ids(), set())


if __name__ == "__main__":
    unittest.main()
