"""Every preset key is a known setting and every value passes the options registry.

Presets and DEFAULT in config.py use literals, so a typo or an out-of-range value
would otherwise only show up when a user picks that preset.
"""

import unittest

from wpe_linux.config import DEFAULTS, PRESETS
from wpe_linux.options import OPTIONS, coerce_option


class PresetsTest(unittest.TestCase):
    def test_preset_keys_are_known_options(self):
        for name, values in PRESETS.items():
            for key in values:
                with self.subTest(preset=name, key=key):
                    self.assertIn(key, OPTIONS)

    def test_preset_values_pass_validation(self):
        for name, values in PRESETS.items():
            for key, value in values.items():
                with self.subTest(preset=name, key=key):
                    self.assertEqual(coerce_option(OPTIONS[key], value), value)

    def test_default_engine_values_pass_validation(self):
        for key, value in DEFAULTS["engine"].items():
            if key not in OPTIONS or value is None:
                continue
            with self.subTest(key=key):
                self.assertEqual(coerce_option(OPTIONS[key], value), value)


if __name__ == "__main__":
    unittest.main()
