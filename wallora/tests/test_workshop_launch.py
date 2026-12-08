"""Кнопка «Скачать»: ссылка уходит в Steam любым доступным способом."""

from __future__ import annotations

import unittest
from unittest import mock

from wpe_linux import workshop


class FakeSteam:
    installed: set[str] = set()
    subscribed: set[str] = set()


class OpenWorkshopItemTests(unittest.TestCase):
    def setUp(self) -> None:
        patcher = mock.patch.object(workshop, "discover_steam", return_value=FakeSteam())
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_prefers_steam_command(self) -> None:
        with mock.patch.object(workshop.shutil, "which", side_effect=lambda n: f"/usr/bin/{n}" if n == "steam" else None), \
                mock.patch.object(workshop.subprocess, "Popen") as popen:
            ok, _message = workshop.open_workshop_item("123")
        self.assertTrue(ok)
        self.assertEqual(popen.call_args.args[0], ["steam", "steam://url/CommunityFilePage/123"])

    def test_falls_back_to_xdg_open(self) -> None:
        with mock.patch.object(workshop.shutil, "which", side_effect=lambda n: "/usr/bin/xdg-open" if n == "xdg-open" else None), \
                mock.patch.object(workshop.subprocess, "Popen") as popen:
            ok, _message = workshop.open_workshop_item("123")
        self.assertTrue(ok)
        self.assertEqual(popen.call_args.args[0][0], "xdg-open")

    def test_reports_failure_when_nothing_can_launch(self) -> None:
        with mock.patch.object(workshop.shutil, "which", return_value=None), \
                mock.patch.object(workshop.subprocess, "Popen") as popen:
            ok, message = workshop.open_workshop_item("123")
        self.assertFalse(ok)
        self.assertIn("steam://url/CommunityFilePage/123", message)
        popen.assert_not_called()


if __name__ == "__main__":
    unittest.main()
