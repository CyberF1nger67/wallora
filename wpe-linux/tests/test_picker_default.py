"""Выбор окна пикера: GTK по умолчанию, Tk — запасной вариант и WPE_PICKER=tk."""

from __future__ import annotations

import os
import unittest
from unittest import mock

from wpe_linux import picker


class PickerChoiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.env = mock.patch.dict(os.environ, {}, clear=False)
        self.env.start()
        self.addCleanup(self.env.stop)
        os.environ.pop("WPE_PICKER", None)

    def _run(self, *, gtk_available: bool, display_problem=None, env: str | None = None):
        if env is None:
            os.environ.pop("WPE_PICKER", None)
        else:
            os.environ["WPE_PICKER"] = env
        gtk_run = mock.Mock(return_value=0)
        tk_check = mock.Mock(return_value="no display")  # Tk сразу выходит, без окна
        with mock.patch("wpe_linux.gtk_common.available", return_value=gtk_available), \
             mock.patch("wpe_linux.gtk_common.display_problem", return_value=display_problem), \
             mock.patch("wpe_linux.gtk_picker.run_gtk_picker", gtk_run), \
             mock.patch.object(picker, "check_display", tk_check), \
             mock.patch("builtins.print"):
            code = picker.run_picker(lambda *a, **k: {})
        return code, gtk_run, tk_check

    def test_gtk_is_default_when_available(self) -> None:
        code, gtk_run, tk_check = self._run(gtk_available=True)
        gtk_run.assert_called_once()
        tk_check.assert_not_called()
        self.assertEqual(code, 0)

    def test_tk_when_forced(self) -> None:
        _code, gtk_run, tk_check = self._run(gtk_available=True, env="tk")
        gtk_run.assert_not_called()
        tk_check.assert_called_once()

    def test_tk_fallback_without_gtk(self) -> None:
        _code, gtk_run, tk_check = self._run(gtk_available=False)
        gtk_run.assert_not_called()
        tk_check.assert_called_once()

    def test_tk_fallback_without_display(self) -> None:
        _code, gtk_run, tk_check = self._run(gtk_available=True, display_problem="нет дисплея")
        gtk_run.assert_not_called()
        tk_check.assert_called_once()


if __name__ == "__main__":
    unittest.main()
