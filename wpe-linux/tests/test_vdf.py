"""Unit tests for the dependency-free VDF parser."""

from __future__ import annotations

import unittest

from wpe_linux import vdf


class VdfTests(unittest.TestCase):
    def test_nested_blocks_and_comments(self) -> None:
        document = vdf.loads(
            """
            // leading comment
            "AppWorkshop"
            {
                "appid" "431960" // trailing comment
                "WorkshopItemsInstalled"
                {
                    "123"
                    {
                        "manifest" "abc"
                        "size" "42"
                    }
                }
            }
            """
        )
        self.assertEqual(document["AppWorkshop"]["appid"], "431960")
        item = document["AppWorkshop"]["WorkshopItemsInstalled"]["123"]
        self.assertEqual(item["manifest"], "abc")
        self.assertEqual(item["size"], "42")

    def test_escapes(self) -> None:
        document = vdf.loads(r'"key" "a\"b\\c\n"')
        self.assertEqual(document["key"], 'a"b\\c\n')

    def test_unquoted_tokens(self) -> None:
        document = vdf.loads("root { key value }")
        self.assertEqual(document, {"root": {"key": "value"}})

    def test_duplicate_keys_last_wins(self) -> None:
        document = vdf.loads('"key" "first" "key" "second"')
        self.assertEqual(document["key"], "second")

    def test_invalid_document(self) -> None:
        with self.assertRaises(vdf.VDFError):
            vdf.loads('"root" { "key" "value"')

    def test_helpers(self) -> None:
        document = vdf.loads('"root" { "a" { "b" "c" } }')
        self.assertEqual(vdf.find_first(document, "b"), "c")
        self.assertIn("a", list(vdf.walk_keys(document)))


if __name__ == "__main__":
    unittest.main()
