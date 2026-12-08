"""cover_geometry is shared by the Tk and GTK pickers; it must keep the crop math exact."""

import unittest

from wpe_linux.pickerlogic import cover_geometry


class CoverGeometryTest(unittest.TestCase):
    def test_wide_source_is_cropped_horizontally(self):
        # 400x100 into 100x100: scale to 400x100, crop 150px from each side.
        self.assertEqual(cover_geometry(400, 100, 100, 100), (400, 100, 150, 0))

    def test_tall_source_is_cropped_vertically(self):
        self.assertEqual(cover_geometry(100, 400, 100, 100), (100, 400, 0, 150))

    def test_matching_aspect_has_no_offset(self):
        self.assertEqual(cover_geometry(200, 100, 100, 50), (100, 50, 0, 0))

    def test_small_source_is_upscaled_to_cover(self):
        scaled_w, scaled_h, left, top = cover_geometry(50, 50, 100, 80)
        self.assertGreaterEqual(scaled_w, 100)
        self.assertGreaterEqual(scaled_h, 80)
        self.assertEqual((left, top), ((scaled_w - 100) // 2, (scaled_h - 80) // 2))
        self.assertEqual((scaled_w, scaled_h), (100, 100))


if __name__ == "__main__":
    unittest.main()
