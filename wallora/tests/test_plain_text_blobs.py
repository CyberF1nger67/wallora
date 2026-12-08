"""Wallpaper descriptions: long ASCII blocks (links, base64) do not end up in labels in full."""

import unittest

from wallora.pickerlogic import plain_text


class PlainTextBlobTests(unittest.TestCase):
    def test_long_opaque_run_is_replaced(self) -> None:
        blob = "ahrefhttpslinktreebaotaobaoimgsrchttpsigiphycommediav1y2lkptc5mgi3njexeda3etnj"
        self.assertEqual(plain_text(blob), "…")

    def test_html_link_still_keeps_its_text(self) -> None:
        self.assertEqual(plain_text('<a href="https://example.com/x">Link</a>'), "Link")

    def test_chinese_text_is_not_touched(self) -> None:
        self.assertEqual(plain_text("光标花瓣<br>Cursor petal"), "光标花瓣\nCursor petal")

    def test_short_words_are_kept(self) -> None:
        self.assertEqual(plain_text("Clock Color"), "Clock Color")


if __name__ == "__main__":
    unittest.main()
