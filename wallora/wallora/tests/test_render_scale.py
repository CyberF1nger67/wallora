"""render_scale comes from the options registry; out-of-range input falls back to 1.0."""

import re
import unittest
from pathlib import Path

from wallora import engine
from wallora.options import OPTIONS

# The engine source (vendored in engine-src) has the C++ bounds check; it must match the Python registry.
ENGINE_CHECK = (Path(__file__).resolve().parents[2] / "engine-src" / "src" / "WallpaperEngine"
                / "Application" / "ApplicationContext.cpp")


class RenderScaleTest(unittest.TestCase):
    def test_bounds_come_from_registry(self):
        self.assertEqual(engine._RENDER_SCALE, OPTIONS["render_scale"])
        self.assertEqual((engine._RENDER_SCALE.lo, engine._RENDER_SCALE.hi), (0.25, 1.0))

    @unittest.skipUnless(ENGINE_CHECK.exists(), "engine-src не найден")
    def test_engine_bounds_match_registry(self):
        text = ENGINE_CHECK.read_text(encoding="utf-8")
        bounds = re.findall(r"scale < ([0-9.]+)f \|\| scale > ([0-9.]+)f", text)
        self.assertEqual(len(bounds), 1, "проверка границ в движке не найдена или их несколько")
        lo, hi = (float(x) for x in bounds[0])
        self.assertEqual((lo, hi), (OPTIONS["render_scale"].lo, OPTIONS["render_scale"].hi))

    def test_valid_values_pass_through(self):
        self.assertEqual(engine._render_scale(0.75), 0.75)
        self.assertEqual(engine._render_scale("0.5"), 0.5)
        self.assertEqual(engine._render_scale(0.25), 0.25)

    def test_missing_value_defaults_to_one(self):
        self.assertEqual(engine._render_scale(None), 1.0)
        self.assertEqual(engine._render_scale(0), 1.0)

    def test_out_of_range_falls_back_to_one(self):
        self.assertEqual(engine._render_scale(2.0), 1.0)
        self.assertEqual(engine._render_scale(0.1), 1.0)

    def test_garbage_falls_back_to_one(self):
        self.assertEqual(engine._render_scale("big"), 1.0)


if __name__ == "__main__":
    unittest.main()
