"""Interface language: switching, persistence, and translation coverage.

Coverage tests fail when a user-visible Russian string has no English entry,
so a new string cannot quietly stay in Russian.
"""

import ast
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from wpe_linux import i18n, paths, pickerlogic, settings_schema
from wpe_linux.options import OPTIONS

SRC = Path(__file__).resolve().parents[1] / "src" / "wpe_linux"
CYRILLIC = re.compile(r"[А-Яа-яЁё]")


def _tr_keys_in_sources():
    keys = set()
    for path in SRC.glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if (isinstance(node, ast.Call) and getattr(node.func, "id", "") == "tr"
                    and node.args and isinstance(node.args[0], ast.Constant)
                    and isinstance(node.args[0].value, str)):
                keys.add(node.args[0].value)
    return keys


def _display_strings():
    """Labels that are passed through tr() at display time, not at the call site."""
    out = set()
    for opt in OPTIONS.values():
        out.add(opt.label)
        out.update(label for _code, label in opt.choice_labels)
    for title, rows in settings_schema.GROUPS:
        out.add(title)
        for _key, label, kind, extra in rows:
            out.add(label)
            if kind == "choice":
                out.update(text for _code, text in extra)
    out.update(label for _code, label in settings_schema.MODE_LABELS)
    out.update(settings_schema.MODE_HINTS.values())
    out.update({settings_schema.SETTINGS_NOTE, settings_schema.STEAM_NOTE, "Steam", "Режим"})
    out.update(pickerlogic.TYPE_NAMES.values())
    return out


class LanguageSwitchTest(unittest.TestCase):
    def tearDown(self):
        i18n.set_language("ru")

    def test_russian_is_the_default_and_passes_text_through(self):
        i18n.set_language("ru")
        self.assertEqual(i18n.tr("Сохранить"), "Сохранить")

    def test_english_translates_known_text_and_keeps_unknown_text(self):
        i18n.set_language("en")
        self.assertEqual(i18n.tr("Сохранить"), "Save")
        self.assertEqual(i18n.tr("текст без перевода"), "текст без перевода")

    def test_unknown_language_falls_back_to_russian(self):
        self.assertEqual(i18n.normalise_language("fr"), "ru")
        self.assertEqual(i18n.normalise_language(None), "ru")
        self.assertEqual(i18n.normalise_language(" EN "), "en")

    def test_saved_language_round_trips_through_the_config_dir(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(paths, "CONFIG_DIR", Path(tmp)):
            self.assertEqual(i18n.load_saved_language(), "ru")
            i18n.save_language("en")
            self.assertEqual(i18n.get_language(), "en")
            i18n.set_language("ru")
            self.assertEqual(i18n.load_saved_language(), "en")


class CoverageTest(unittest.TestCase):
    def test_every_tr_call_has_an_english_entry(self):
        missing = sorted(k for k in _tr_keys_in_sources() if k not in i18n._EN)
        self.assertEqual(missing, [])

    def test_every_display_label_has_an_english_entry(self):
        # Строки без кириллицы (Border, NVDEC, Steam) уже по-английски и перевода не требуют.
        missing = sorted(s for s in _display_strings() if CYRILLIC.search(s) and s not in i18n._EN)
        self.assertEqual(missing, [])

    def test_english_entries_are_not_empty(self):
        self.assertEqual([k for k, v in i18n._EN.items() if not v.strip()], [])


class ChoiceRoundTripTest(unittest.TestCase):
    """Choice labels are the identity used by the forms, so they must match after translation."""

    def tearDown(self):
        i18n.set_language("ru")

    def test_english_choice_round_trip(self):
        i18n.set_language("en")
        pairs = [(code, i18n.tr(label)) for code, label in OPTIONS["texture_quality"].choice_labels]
        for code, label in pairs:
            with self.subTest(code=code):
                self.assertEqual(pickerlogic.field_text("choice", pairs, code), label)
                self.assertEqual(pickerlogic.parse_field("choice", pairs, label), code)


if __name__ == "__main__":
    unittest.main()
