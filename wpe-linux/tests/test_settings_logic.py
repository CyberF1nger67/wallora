"""Settings-window logic shared by the Tk and GTK dialogs (no UI needed)."""

import unittest

from wpe_linux import settings_schema as schema
from wpe_linux.config import PRESETS


class ModeChangesTests(unittest.TestCase):
    def test_preset_modes_set_their_values(self):
        for mode in ("performance", "balanced", "quality"):
            hint, values = schema.mode_changes(mode)
            self.assertEqual(values, PRESETS[mode])
            self.assertEqual(hint, schema.MODE_HINTS[mode])

    def test_custom_sets_nothing_but_gives_its_hint(self):
        hint, values = schema.mode_changes("custom")
        self.assertEqual(values, {})
        self.assertEqual(hint, schema.MODE_HINTS["custom"])

    def test_returned_values_are_a_copy(self):
        _hint, values = schema.mode_changes("balanced")
        values["fps"] = 999
        self.assertNotEqual(PRESETS["balanced"]["fps"], 999)

    def test_mode_codes_follow_the_labels(self):
        self.assertEqual(schema.MODE_CODES, [code for code, _ in schema.MODE_LABELS])


class SaveGlobalTests(unittest.TestCase):
    def test_success_returns_the_daemon_result(self):
        calls = []

        def request(cmd, **payload):
            calls.append((cmd, payload))
            return {"settings": {"fps": 30}}

        result, error = schema.save_global(lambda: {"fps": 30}, request)
        self.assertIsNone(error)
        self.assertEqual(result, {"settings": {"fps": 30}})
        self.assertEqual(calls, [("set-global", {"values": {"fps": 30}})])

    def test_bad_form_value_is_reported_and_not_sent(self):
        def read():
            raise ValueError("fps must be a number")

        def request(cmd, **payload):
            raise AssertionError("must not be sent")

        result, error = schema.save_global(read, request)
        self.assertIsNone(result)
        self.assertEqual(error, "Проверьте значения: fps must be a number")

    def test_daemon_refusal_gives_its_message(self):
        def request(cmd, **payload):
            raise SystemExit("backend must be one of auto")

        result, error = schema.save_global(lambda: {}, request)
        self.assertIsNone(result)
        self.assertEqual(error, "backend must be one of auto")

    def test_empty_refusal_gets_a_default_message(self):
        def request(cmd, **payload):
            raise SystemExit("")

        self.assertEqual(schema.save_global(lambda: {}, request), (None, "Не удалось сохранить"))


if __name__ == "__main__":
    unittest.main()
