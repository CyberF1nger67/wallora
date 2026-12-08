"""Display discovery parsers for KDE, GNOME, Niri and X11."""

from __future__ import annotations

import unittest

from wpe_linux import displays


KSCREEN_SAMPLE = """
{
  "outputs": [
    {
      "name": "DP-1",
      "connected": true,
      "enabled": true,
      "id": 1,
      "priority": 0,
      "pos": {"x": 0, "y": 0},
      "size": {"width": 2560, "height": 1440},
      "scale": 1.0,
      "currentModeId": "2",
      "modes": [
        {"id": "2", "refreshRate": 144.0, "size": {"width": 2560, "height": 1440}}
      ]
    },
    {
      "name": "HDMI-A-1",
      "connected": true,
      "enabled": true,
      "id": 2,
      "priority": 1,
      "pos": {"x": 2560, "y": 0},
      "size": {"width": 1920, "height": 1080},
      "scale": 1.0,
      "currentModeId": "3",
      "modes": [
        {"id": "3", "refreshRate": 60.0, "size": {"width": 1920, "height": 1080}}
      ]
    }
  ]
}
"""

WAYLAND_INFO_SAMPLE = """
interface: 'wl_output',                                  version:  4, name: 64
	name: HDMI-A-1
	description: IPS
	x: 0, y: 0, scale: 1,
	mode:
		width: 1920 px, height: 1080 px, refresh: 120.001 Hz,
		flags: current
interface: 'zwlr_layer_shell_v1',                        version:  5, name: 62
interface: 'wl_output',                                  version:  4, name: 65
	name: DP-2
	x: 1920, y: 0, scale: 2,
	mode:
		width: 3840 px, height: 2160 px, refresh: 60.000 Hz,
		flags: current
"""

XRANDR_SAMPLE = """
Screen 0: minimum 16 x 16, current 4480 x 1440, maximum 32767 x 32767
DP-1 connected primary 2560x1440+0+0 (normal left inverted right x axis y axis) 600mm x 340mm
   2560x1440    144.00*+
HDMI-A-1 connected 1920x1080+2560+0 (normal left inverted right x axis y axis) 530mm x 290mm
   1920x1080     60.00*+
"""

NIRI_SAMPLE = """
{
  "HDMI-A-1": {
    "name": "HDMI-A-1",
    "logical": {"x": 0, "y": 0, "width": 1920, "height": 1080, "scale": 1.0},
    "primary": true,
    "current_mode": 0,
    "modes": [{"width": 1920, "height": 1080, "refresh_rate": 120000}]
  }
}
"""


class DisplayTests(unittest.TestCase):
    def test_kscreen(self) -> None:
        result = displays.parse_kscreen(KSCREEN_SAMPLE)
        self.assertEqual([d.name for d in result], ["DP-1", "HDMI-A-1"])
        self.assertEqual(result[0].geometry, (0, 0, 2560, 1440))
        self.assertEqual(result[1].x, 2560)
        self.assertTrue(result[0].primary)
        self.assertAlmostEqual(result[0].refresh, 144.0)

    def test_wayland_info_scaled_output(self) -> None:
        result = displays.parse_wayland_info(WAYLAND_INFO_SAMPLE)
        self.assertEqual(len(result), 2)
        self.assertEqual(result[0].refresh, 120.001)
        self.assertEqual((result[1].width, result[1].height), (1920, 1080))
        self.assertEqual(result[1].scale, 2.0)

    def test_xrandr(self) -> None:
        result = displays.parse_xrandr(XRANDR_SAMPLE)
        self.assertEqual(len(result), 2)
        self.assertEqual(result[1].geometry, (2560, 0, 1920, 1080))
        self.assertTrue(result[0].primary)

    def test_niri(self) -> None:
        result = displays.parse_niri(NIRI_SAMPLE)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0].name, "HDMI-A-1")
        self.assertEqual((result[0].width, result[0].height), (1920, 1080))
        self.assertAlmostEqual(result[0].refresh, 120.0)

    def test_gnome(self) -> None:
        state = (
            1,
            [],
            [
                (0, 0, 2.0, 0, True, [("eDP-1", "3840x2160@60", [])]),
                (1920, 0, 1.0, 0, False, [("HDMI-1", "1920x1080@60", [])]),
            ],
            {},
            {},
        )
        result = displays.parse_gnome(state)
        self.assertEqual([d.name for d in result], ["eDP-1", "HDMI-1"])
        self.assertEqual((result[0].width, result[0].height), (1920, 1080))
        self.assertAlmostEqual(result[0].scale, 2.0)

    def test_match_display(self) -> None:
        result = displays.parse_kscreen(KSCREEN_SAMPLE)
        self.assertEqual(displays.match_display(result, "HDMI-A-1").name, "HDMI-A-1")
        self.assertEqual(displays.match_display(result, "DP").name, "DP-1")
        self.assertEqual(displays.match_display(result, "primary").name, "DP-1")
        self.assertIsNone(displays.match_display(result, "missing"))


if __name__ == "__main__":
    unittest.main()
