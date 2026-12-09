"""Whole-number settings: defaults, clamping, and a clear error for values that are not numbers."""

import unittest

from wallora import engine
from wallora.errors import EngineError


class IntSettingTest(unittest.TestCase):
    def test_number_passes_through(self):
        self.assertEqual(engine.int_setting("60", 30, "fps", 1, 480), 60)
        self.assertEqual(engine.int_setting(45, 30, "fps", 1, 480), 45)

    def test_empty_uses_default(self):
        self.assertEqual(engine.int_setting(None, 30, "fps", 1, 480), 30)
        self.assertEqual(engine.int_setting("", 30, "fps", 1, 480), 30)

    def test_out_of_range_is_clamped(self):
        self.assertEqual(engine.int_setting(9999, 30, "fps", 1, 480), 480)
        self.assertEqual(engine.int_setting(-5, 0, "volume", 0, 100), 0)

    def test_text_that_is_not_a_number_is_an_engine_error(self):
        with self.assertRaises(EngineError) as ctx:
            engine.int_setting("abc", 30, "fps", 1, 480)
        self.assertIn("fps", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
