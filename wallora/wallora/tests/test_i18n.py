"""Interface language: switching, persistence, and translation coverage.

Coverage tests fail when a user-visible Russian string has no English entry,
so a new string cannot quietly stay in Russian.
"""

import ast
import re
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from wallora import i18n, paths, pickerlogic, picker_launch, settings_schema
from wallora.options import OPTIONS

SRC = Path(__file__).resolve().parents[1] / "src" / "wallora"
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

    def test_language_is_stored_in_config_json_and_normalised(self):
        from wallora.config import Config
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            config = Config.load(path)
            self.assertEqual(config.data["ui"]["language"], "ru")
            config.data["ui"]["language"] = "fr"
            config.save()
            self.assertEqual(Config.load(path).data["ui"]["language"], "ru")

    def test_legacy_language_file_is_imported_once_and_removed(self):
        from wallora.config import Config
        with tempfile.TemporaryDirectory() as tmp:
            legacy = Path(tmp) / "language"
            legacy.write_text("en\n", encoding="utf-8")
            path = Path(tmp) / "config.json"
            self.assertEqual(Config.load(path).data["ui"]["language"], "en")
            self.assertFalse(legacy.exists())
            # A later file must not be overridden by a stale legacy file.
            legacy.write_text("ru\n", encoding="utf-8")
            self.assertEqual(Config.load(path).data["ui"]["language"], "en")

    def test_picker_reads_the_language_without_writing_anything(self):
        from wallora import picker_launch
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_text('{"ui": {"language": "en"}}', encoding="utf-8")
            with mock.patch.object(paths, "CONFIG_DIR", Path(tmp)), \
                    mock.patch.object(paths, "config_file", return_value=path):
                before = path.read_text(encoding="utf-8")
                self.assertEqual(picker_launch._saved_language(), "en")
                self.assertEqual(path.read_text(encoding="utf-8"), before)


class CoverageTest(unittest.TestCase):
    def test_every_tr_call_has_an_english_entry(self):
        missing = sorted(k for k in _tr_keys_in_sources() if k not in i18n._EN)
        self.assertEqual(missing, [])

    def test_every_display_label_has_an_english_entry(self):
        # Strings without Cyrillic (Border, NVDEC, Steam) are already in English and need no translation.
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


class RunPickerTest(unittest.TestCase):
    """The picker runs in this process; its exit code is returned unchanged."""

    def test_run_picker_returns_the_picker_exit_code(self):
        fake_common = types.SimpleNamespace(available=lambda: True, display_problem=lambda: None)
        for code in (0, 1):
            fake_picker = types.SimpleNamespace(run_gtk_picker=lambda request, code=code: code)
            with self.subTest(code=code), mock.patch.dict(sys.modules, {
                    "wallora.gtk_common": fake_common, "wallora.gtk_picker": fake_picker}):
                self.assertEqual(picker_launch.run_picker(lambda *a, **k: {}), code)

    def test_run_picker_starts_in_the_language_from_config(self):
        fake_common = types.SimpleNamespace(available=lambda: True, display_problem=lambda: None)
        seen = []
        fake_picker = types.SimpleNamespace(run_gtk_picker=lambda request: seen.append(i18n.get_language()) or 0)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_text('{"ui": {"language": "en"}}', encoding="utf-8")
            with mock.patch.object(paths, "config_file", return_value=path), \
                    mock.patch.dict(sys.modules, {"wallora.gtk_common": fake_common,
                                                  "wallora.gtk_picker": fake_picker}):
                picker_launch.run_picker(lambda *a, **k: {})
        self.assertEqual(seen, ["en"])
        i18n.set_language("ru")


if __name__ == "__main__":
    unittest.main()
