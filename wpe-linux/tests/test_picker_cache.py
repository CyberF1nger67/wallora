"""Picker thumbnail cache and grid rebuild rules."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from wpe_linux import picker


class ImageKeyTests(unittest.TestCase):
    def test_key_changes_when_preview_file_is_replaced(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "preview.jpg"
            path.write_bytes(b"one")
            first = picker._image_key("card", str(path))
            os.utime(path, ns=(1_000_000_000, 2_000_000_000))
            second = picker._image_key("card", str(path))
            self.assertNotEqual(first, second)

    def test_missing_preview_has_a_stable_key(self):
        self.assertEqual(picker._image_key("card", None), ("card", None, 0))
        self.assertEqual(picker._image_key("card", "/nonexistent/x.jpg"), ("card", "/nonexistent/x.jpg", 0))


class CardKeyTests(unittest.TestCase):
    def test_same_visible_content_gives_same_key(self):
        entry = {"ref": "workshop:1", "title": "A", "preview": "p.jpg", "type": "video",
                 "supported": True, "audio": False, "tags": ["x"], "description": "one"}
        changed_description_only = dict(entry, description="two")
        self.assertEqual(picker._card_key(entry), picker._card_key(changed_description_only))

    def test_title_change_gives_new_key(self):
        a = {"ref": "workshop:1", "title": "A"}
        b = {"ref": "workshop:1", "title": "B"}
        self.assertNotEqual(picker._card_key(a), picker._card_key(b))


@unittest.skipUnless(picker.pillow_module() is not None, "Pillow is not installed")
class DraftDecodeTests(unittest.TestCase):
    def test_jpeg_is_decoded_at_reduced_size_for_the_card(self):
        from PIL import Image

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "big.jpg"
            Image.new("RGB", (1920, 1080), (40, 120, 200)).save(path, "JPEG", quality=85)
            with Image.open(path) as source:
                source.draft("RGB", (234 * 2, 130 * 2))
                # The decoder picks the largest reduction that still covers 2x the card,
                # so it works on 480x270 instead of the full 1920x1080.
                self.assertEqual(source.size, (480, 270))


if __name__ == "__main__":
    unittest.main()
