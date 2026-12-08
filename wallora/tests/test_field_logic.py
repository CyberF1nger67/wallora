"""Pure field logic shared by the Tk and GTK pickers (no GUI needed)."""

from __future__ import annotations

import unittest

from wpe_linux import pickerlogic as logic


class FieldLogicTests(unittest.TestCase):
    def test_int_and_float_parse_from_text(self) -> None:
        self.assertEqual(logic.parse_field("int", (1, 480), " 60 "), 60)
        self.assertEqual(logic.parse_field("int", (1, 480), "59.6"), 59)
        self.assertEqual(logic.parse_field("float", (0.25, 1.0, 0.05, False), "0.5"), 0.5)
        self.assertEqual(logic.parse_field("float", (0, 10, 1, True), "7"), 7)

    def test_bad_number_raises_value_error(self) -> None:
        with self.assertRaises(ValueError):
            logic.parse_field("int", (1, 480), "много")

    def test_choice_maps_label_back_to_code(self) -> None:
        pairs = [("linear", "Линейно"), ("nearest", "Ближайший")]
        self.assertEqual(logic.parse_field("choice", pairs, "Ближайший"), "nearest")
        self.assertEqual(logic.parse_field("choice", pairs, "неизвестно"), "неизвестно")
        self.assertEqual(logic.field_text("choice", pairs, "linear"), "Линейно")
        self.assertEqual(logic.field_text("choice", pairs, None), "Линейно")

    def test_text_and_bool(self) -> None:
        self.assertTrue(logic.parse_field("bool", None, 1))
        self.assertEqual(logic.parse_field("text", None, "  x "), "  x ")
        self.assertEqual(logic.field_text("text", None, None), "")
        self.assertEqual(logic.field_text("int", (5, 9), None), "5")


if __name__ == "__main__":
    unittest.main()
