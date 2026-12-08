import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from wpe_linux import workshop_store as store


SAMPLE = {
    "response": {
        "total": 2,
        "publishedfiledetails": [
            {"publishedfileid": "111", "title": "Neon", "preview_url": "https://cdn/a.gif",
             "subscriptions": 4200, "tags": [{"tag": "Anime"}, {"tag": "Video"}]},
            {"publishedfileid": "", "title": "broken"},
            {"publishedfileid": "222", "title": None, "preview_url": ""},
        ],
    }
}


class StoreParsingTests(unittest.TestCase):
    def test_parse_skips_items_without_id(self):
        items = store.parse_query_response(SAMPLE)
        self.assertEqual([i["id"] for i in items], ["111", "222"])
        self.assertEqual(items[0]["subscriptions"], 4200)
        self.assertEqual(items[0]["tags"], ["Anime", "Video"])
        self.assertEqual(items[1]["title"], "Item 222")

    def test_parse_empty_answer(self):
        self.assertEqual(store.parse_query_response({}), [])
        self.assertEqual(store.parse_query_response({"response": {}}), [])

    def test_query_url_contains_app_sort_page_and_search(self):
        url = store.build_query_url("KEY", "neon city", "recent", 3)
        self.assertIn("appid=431960", url)
        self.assertIn("query_type=1", url)
        self.assertIn("page=3", url)
        self.assertIn("search_text=neon+city", url)
        self.assertIn("key=KEY", url)

    def test_unknown_sort_falls_back_to_trend(self):
        self.assertEqual(store.sort_query_type("bogus"), 12)

    def test_no_search_text_omits_parameter(self):
        self.assertNotIn("search_text", store.build_query_url("K", "   ", "trend", 1))


class ApiKeyTests(unittest.TestCase):
    def test_environment_wins(self):
        with mock.patch.dict(os.environ, {"WPE_STEAM_API_KEY": " abc "}):
            self.assertEqual(store.api_key(), "abc")

    def test_key_file_next_to_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "config.json"
            with mock.patch.dict(os.environ, {}, clear=False), \
                 mock.patch.object(store.paths, "config_file", return_value=cfg):
                os.environ.pop("WPE_STEAM_API_KEY", None)
                self.assertIsNone(store.api_key())
                (Path(tmp) / "steam_api_key").write_text("filekey\n")
                self.assertEqual(store.api_key(), "filekey")


if __name__ == "__main__":
    unittest.main()


class FilterUrlTests(unittest.TestCase):
    def test_type_and_genres_become_required_tags(self):
        url = store.build_query_url("K", "", "trend", 1, type_tag="Scene", genres=["Anime", "Space"])
        self.assertIn("requiredtags%5B0%5D=Scene", url)
        self.assertIn("requiredtags%5B1%5D=Anime", url)
        self.assertIn("requiredtags%5B2%5D=Space", url)
        self.assertIn("match_all_tags=true", url)

    def test_no_tags_means_no_tag_parameters(self):
        url = store.build_query_url("K", "", "trend", 1)
        self.assertNotIn("requiredtags", url)
        self.assertNotIn("match_all_tags", url)

    def test_mature_is_excluded_only_when_asked(self):
        self.assertIn("excludedtags", store.build_query_url("K", "", "trend", 1, exclude_mature=True))
        self.assertNotIn("excludedtags", store.build_query_url("K", "", "trend", 1, exclude_mature=False))

    def test_period_applies_to_trend_only(self):
        self.assertIn("days=7", store.build_query_url("K", "", "trend", 1, days=7))
        self.assertNotIn("days=", store.build_query_url("K", "", "recent", 1, days=7))


class SteamKeyCheckTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.cfg = Path(self._tmp.name) / "config.json"
        patcher = mock.patch.object(store.paths, "config_file", return_value=self.cfg)
        patcher.start()
        self.addCleanup(patcher.stop)
        env = mock.patch.dict(os.environ, {}, clear=False)
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("WPE_STEAM_API_KEY", None)
        self.addCleanup(self._tmp.cleanup)

    def test_hint_shows_only_last_four_characters(self):
        key = "0123456789ABCDEF0123456789ABCDEF"
        store.save_api_key(key)
        self.assertEqual(store.key_hint(), "CDEF")
        self.assertNotIn(key, repr(store.key_hint()))

    def test_hint_is_none_for_broken_file(self):
        store.key_file().write_text("not-a-key\n", encoding="utf-8")
        self.assertIsNone(store.key_hint())

    def test_verify_accepts_valid_answer(self):
        body = b'{"response": {"total": 0, "publishedfiledetails": []}}'
        response = mock.MagicMock()
        response.read.return_value = body
        cm = mock.MagicMock()
        cm.__enter__.return_value = response
        with mock.patch.object(store.urllib.request, "urlopen", return_value=cm) as opened:
            store.verify_api_key("0123456789ABCDEF0123456789ABCDEF")
        self.assertIn("key=0123456789ABCDEF0123456789ABCDEF", opened.call_args[0][0])

    def test_verify_explains_rejected_key(self):
        import urllib.error

        err = urllib.error.HTTPError("https://api", 403, "Forbidden", {}, None)
        with mock.patch.object(store.urllib.request, "urlopen", side_effect=err):
            with self.assertRaises(store.StoreError) as ctx:
                store.verify_api_key("0123456789ABCDEF0123456789ABCDEF")
        self.assertIn("не принял", str(ctx.exception))

    def test_verify_reports_network_problem(self):
        with mock.patch.object(store.urllib.request, "urlopen", side_effect=OSError("no route")):
            with self.assertRaises(store.StoreError) as ctx:
                store.verify_api_key("0123456789ABCDEF0123456789ABCDEF")
        self.assertIn("Нет связи", str(ctx.exception))

    def test_verify_rejects_malformed_key_without_network(self):
        with mock.patch.object(store.urllib.request, "urlopen") as opened:
            with self.assertRaises(store.StoreError):
                store.verify_api_key("short")
        opened.assert_not_called()

    def test_verify_without_any_key_fails_fast(self):
        with mock.patch.object(store.urllib.request, "urlopen") as opened:
            with self.assertRaises(store.StoreError):
                store.verify_api_key(None)
        opened.assert_not_called()
