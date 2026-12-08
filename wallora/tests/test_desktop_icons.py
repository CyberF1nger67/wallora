import unittest
from unittest import mock

from wpe_linux import desktop_icons


def fake_run(installed, enabled, record=None):
    def run(args):
        if args == ["list"]:
            return "\n".join(installed) + "\n"
        if args == ["list", "--enabled"]:
            return "\n".join(enabled) + "\n"
        if args and args[0] == "enable":
            if record is not None:
                record.append(args[1])
            enabled.append(args[1])
            return ""
        return ""

    return run


class DesktopIconsTests(unittest.TestCase):
    def test_provider_detection(self):
        self.assertTrue(desktop_icons.is_provider("ding@rastersoft.com"))
        self.assertTrue(desktop_icons.is_provider("gtk4-ding@smedius.gitlab.com"))
        self.assertTrue(desktop_icons.is_provider("desktop-icons@csoriano"))
        self.assertFalse(desktop_icons.is_provider("wpe-linux@local"))
        self.assertFalse(desktop_icons.is_provider("dash-to-dock@micxgx.gmail.com"))

    def test_enables_installed_provider(self):
        record = []
        installed = ["wpe-linux@local", "ding@rastersoft.com", "gtk4-ding@smedius.gitlab.com"]
        with mock.patch.object(desktop_icons, "_run", fake_run(installed, ["wpe-linux@local"], record)):
            result = desktop_icons.ensure_enabled()
        self.assertEqual(result["action"], "enabled")
        self.assertEqual(record, ["gtk4-ding@smedius.gitlab.com"])

    def test_already_enabled_is_left_alone(self):
        record = []
        installed = ["ding@rastersoft.com"]
        with mock.patch.object(desktop_icons, "_run", fake_run(installed, ["ding@rastersoft.com"], record)):
            result = desktop_icons.ensure_enabled()
        self.assertEqual(result["action"], "none")
        self.assertEqual(record, [])

    def test_missing_provider(self):
        with mock.patch.object(desktop_icons, "_run", fake_run(["wpe-linux@local"], [])):
            self.assertEqual(desktop_icons.ensure_enabled()["action"], "missing")

    def test_no_gnome_extensions_tool(self):
        with mock.patch.object(desktop_icons, "_run", return_value=None):
            result = desktop_icons.ensure_enabled()
        self.assertFalse(result["tool"])


if __name__ == "__main__":
    unittest.main()
