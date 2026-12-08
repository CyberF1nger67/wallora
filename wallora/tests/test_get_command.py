import unittest

from wpe_linux.workshop import parse_workshop_id


class ParseWorkshopIdTests(unittest.TestCase):
    def test_bare_id(self):
        self.assertEqual(parse_workshop_id("3012345678"), "3012345678")

    def test_filedetails_link(self):
        url = "https://steamcommunity.com/sharedfiles/filedetails/?id=2846547262"
        self.assertEqual(parse_workshop_id(url), "2846547262")

    def test_link_with_extra_params(self):
        url = "https://steamcommunity.com/sharedfiles/filedetails/?id=123&searchtext=neon"
        self.assertEqual(parse_workshop_id(url), "123")

    def test_steam_url_scheme(self):
        self.assertEqual(parse_workshop_id("steam://url/CommunityFilePage/555"), "555")

    def test_rejects_garbage(self):
        self.assertIsNone(parse_workshop_id("hello"))
        self.assertIsNone(parse_workshop_id(""))
        self.assertIsNone(parse_workshop_id("https://example.com/page"))


if __name__ == "__main__":
    unittest.main()
