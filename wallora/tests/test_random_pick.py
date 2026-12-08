"""Random picks must never choose a built-in Wallpaper Engine project."""

import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from wpe_linux import catalog as cat


def _entry(ref, source):
    return SimpleNamespace(ref=ref, source=source, supported=True, path=Path(ref), title=ref)


class RandomPickTests(unittest.TestCase):
    def test_random_never_returns_builtin(self):
        c = cat.Catalog.__new__(cat.Catalog)
        c.entries = [_entry("default:razer", "default"), _entry("workshop:1", "workshop")]
        for _ in range(20):
            with mock.patch.object(cat.random, "choice", side_effect=lambda seq: seq[0]):
                self.assertEqual(c.resolve("random").source, "workshop")

    def test_random_fails_when_only_builtin_exists(self):
        c = cat.Catalog.__new__(cat.Catalog)
        c.entries = [_entry("default:razer", "default")]
        with self.assertRaises(cat.WallpaperNotFound):
            c.resolve("random")


if __name__ == "__main__":
    unittest.main()
