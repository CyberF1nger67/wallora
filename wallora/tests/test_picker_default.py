"""Picker window: GTK 4 only. Without PyGObject or a display the command exits with an error."""

import sys
import types
import unittest
from unittest import mock

from wallora import picker_launch


class PickerLaunchTests(unittest.TestCase):
    def _run(self, *, available: bool, problem=None):
        gtk_run = mock.Mock(return_value=0)
        fake_gtk = types.ModuleType("wallora.gtk_picker")  # stand in for PyGObject-only module
        fake_gtk.run_gtk_picker = gtk_run
        with mock.patch("wallora.gtk_common.available", return_value=available), \
             mock.patch("wallora.gtk_common.display_problem", return_value=problem), \
             mock.patch.dict(sys.modules, {"wallora.gtk_picker": fake_gtk}), \
             mock.patch("builtins.print") as out:
            code = picker_launch.run_picker(lambda *a, **k: {})
        return code, gtk_run, out

    def test_opens_gtk_when_available(self):
        code, gtk_run, _ = self._run(available=True)
        gtk_run.assert_called_once()
        self.assertEqual(code, 0)

    def test_fails_without_pygobject(self):
        code, gtk_run, out = self._run(available=False)
        gtk_run.assert_not_called()
        self.assertEqual(code, 1)
        self.assertIn("GTK 4", out.call_args_list[0].args[0])

    def test_fails_without_display(self):
        code, gtk_run, _ = self._run(available=True, problem="нет дисплея")
        gtk_run.assert_not_called()
        self.assertEqual(code, 1)

    def test_legacy_tk_setting_is_normalised_to_auto(self):
        from wallora import config

        self.assertNotIn("tk", config.PICKER_CHOICES)


if __name__ == "__main__":
    unittest.main()
