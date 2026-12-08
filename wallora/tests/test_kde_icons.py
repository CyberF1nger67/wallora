import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from wallora import kde_icons
from wallora.engine import Session, layer_for


def kde_session():
    return Session(session_type="wayland", desktop="KDE", wayland=True, x11=True, display=":0")


class LayerTests(unittest.TestCase):
    def test_default_layer_is_bottom_on_kde(self):
        self.assertEqual(layer_for(kde_session(), {}), "bottom")

    def test_kde_icons_uses_background_layer(self):
        self.assertEqual(layer_for(kde_session(), {"kde_icons": True}), "background")

    def test_explicit_layer_wins(self):
        self.assertEqual(layer_for(kde_session(), {"kde_icons": True, "layer": "top"}), "top")


class BackupTests(unittest.TestCase):
    def test_backup_records_previous_wallpaper(self):
        reply = json.dumps({"1": {"plugin": "org.kde.image", "color": ""}})
        with mock.patch.object(kde_icons, "evaluate", return_value=reply):
            self.assertEqual(
                kde_icons.make_transparent(), {"1": {"plugin": "org.kde.image", "color": ""}}
            )

    def test_existing_backup_is_not_overwritten(self):
        reply = json.dumps({"1": {"plugin": "org.kde.color", "color": "0,0,0,0"}})
        old = {"1": {"plugin": "org.kde.image", "color": ""}}
        with mock.patch.object(kde_icons, "evaluate", return_value=reply):
            self.assertEqual(kde_icons.make_transparent(old), old)

    def test_already_transparent_is_not_backed_up(self):
        reply = json.dumps({"2": {"plugin": "org.kde.color", "color": "0, 0, 0, 0"}})
        with mock.patch.object(kde_icons, "evaluate", return_value=reply):
            self.assertEqual(kde_icons.make_transparent(), {})

    def test_unreachable_plasma(self):
        with mock.patch.object(kde_icons, "evaluate", return_value=None):
            self.assertIsNone(kde_icons.make_transparent())

    def test_restore_sanitises_and_defaults_color(self):
        seen = []
        with mock.patch.object(kde_icons, "evaluate", side_effect=lambda s: seen.append(s) or "ok"):
            ok = kde_icons.restore({
                "1": {"plugin": "org.kde.color", "color": ""},
                "x": {"plugin": "org.kde.image", "color": ""},
                "2": {"plugin": "evil\"); bad(", "color": ""},
            })
        self.assertTrue(ok)
        self.assertEqual(len(seen), 1)
        self.assertIn(kde_icons.DEFAULT_COLOR, seen[0])
        self.assertNotIn("bad(", seen[0])


if __name__ == "__main__":
    unittest.main()


class KDEIconsDefaultTests(unittest.TestCase):
    """The icons layer is used only once the Plasma workaround is actually in place."""

    def _config(self, data=None):
        from wallora.config import Config

        config = Config(Path(tempfile.mkdtemp()) / "config.json", data or {})
        config.normalise()
        return config

    def test_default_is_on(self):
        self.assertTrue(self._config().engine["kde_icons"])

    def test_effective_is_off_until_plasma_is_changed(self):
        config = self._config()
        self.assertFalse(config.effective("DP-1")["kde_icons"])

    def test_effective_is_on_once_backup_exists(self):
        config = self._config({"kde_backup": {"DP-1": "x"}})
        self.assertTrue(config.effective("DP-1")["kde_icons"])


class KDEIconsEnsureTests(unittest.TestCase):
    def _daemon(self, is_kde=True, kde_icons=True):
        from wallora.daemon import Daemon

        daemon = Daemon.__new__(Daemon)

        daemon.wire_services()
        daemon.config = SimpleNamespace(
            engine={"kde_icons": kde_icons}, data={}, save=mock.Mock(), displays={},
            assignment=lambda name: None,
        )
        daemon._kde_icons_retry_at = 0.0
        daemon.reconcile = mock.Mock()
        session = SimpleNamespace(is_kde=is_kde)
        return daemon, session

    def test_applies_and_reconciles_on_success(self):
        daemon, session = self._daemon()
        with mock.patch("wallora.daemon.engine_mod.detect_session", return_value=session), \
             mock.patch.object(daemon, "_apply_kde_icons", return_value=None) as apply:
            daemon._ensure_kde_icons()
        apply.assert_called_once_with(True)
        daemon.config.save.assert_called_once()
        daemon.reconcile.assert_called_once()

    def test_retries_later_when_plasma_is_not_ready(self):
        daemon, session = self._daemon()
        with mock.patch("wallora.daemon.engine_mod.detect_session", return_value=session), \
             mock.patch.object(daemon, "_apply_kde_icons", return_value="plasmashell is not running") as apply:
            daemon._ensure_kde_icons()
            daemon._ensure_kde_icons()  # within the retry window: no second attempt
        self.assertEqual(apply.call_count, 1)
        daemon.reconcile.assert_not_called()
        daemon.config.save.assert_not_called()

    def test_does_nothing_outside_plasma_or_when_off(self):
        for is_kde, icons_on in [(False, True), (True, False)]:
            daemon, session = self._daemon(is_kde=is_kde, kde_icons=icons_on)
            with mock.patch("wallora.daemon.engine_mod.detect_session", return_value=session), \
                 mock.patch.object(daemon, "_apply_kde_icons") as apply:
                daemon._ensure_kde_icons()
            apply.assert_not_called()
