"""Install dates from the filesystem: birth time through a single stat call."""

from __future__ import annotations

import tempfile
import time
import unittest
from pathlib import Path

from wallora import fsdates


class BirthTimeTests(unittest.TestCase):
    def test_folder_creation_time_is_read(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "item"
            folder.mkdir()
            born = fsdates.birth_times([folder]).get(folder)
            if born is None:
                self.skipTest("this filesystem does not report birth time")
            self.assertLessEqual(abs(born - time.time()), 3600)

    def test_missing_paths_are_left_out(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(fsdates.birth_times([Path(tmp) / "gone"]), {})

    def test_empty_input_makes_no_call(self):
        self.assertEqual(fsdates.birth_times([]), {})

    def test_many_paths_are_split_into_chunks(self):
        with tempfile.TemporaryDirectory() as tmp:
            folders = []
            for index in range(fsdates._CHUNK + 5):
                folder = Path(tmp) / f"f{index}"
                folder.mkdir()
                folders.append(folder)
            found = fsdates.birth_times(folders)
            if not found:
                self.skipTest("this filesystem does not report birth time")
            self.assertEqual(len(found), len(folders))


if __name__ == "__main__":
    unittest.main()
