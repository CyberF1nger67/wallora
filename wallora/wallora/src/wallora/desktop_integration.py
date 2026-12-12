"""Desktop-environment integration used by the daemon.

Two independent pieces live here:

* KDE Plasma: keep Plasma's own wallpaper transparent while wpe draws on a
  monitor (and restore it afterwards), so Plasma's desktop icons stay visible.
* GNOME: make sure a desktop-icons extension is enabled.

The daemon owns one ``DesktopIntegration`` and delegates to it.  The class keeps
only its own retry state; it reads settings from the shared ``Config`` and asks
the daemon to re-reconcile through a callback.
"""

from __future__ import annotations

import logging
import subprocess
import time
from typing import Callable

from . import desktop_icons as icons_mod
from . import engine as engine_mod
from . import kde_icons as kde_mod
from .config import Config

LOG = logging.getLogger("wallora.daemon")

# Seconds between attempts when Plasma refuses requests (e.g. right after login).
KDE_RETRY_SECONDS = 15.0


class DesktopIntegration:
    def __init__(
        self,
        config_getter: Callable[[], Config],
        reconcile: Callable[[str], None],
        apply_kde: Callable[[bool], str | None] | None = None,
        kde_wanted: Callable[..., bool] | None = None,
    ) -> None:
        self._config = config_getter
        self._reconcile = reconcile
        # The daemon passes its own methods here, so the daemon stays the single
        # entry point (and tests that patch those methods keep working).
        self._apply_kde = apply_kde or self.apply_kde_icons
        self._kde_wanted = kde_wanted or self.kde_wallpaper_wanted
        self._kde_retry_at = 0.0

    # ------------------------------------------------------------------
    # KDE Plasma

    def kde_wallpaper_wanted(self, kde_icons: bool | None = None) -> bool:
        """Plasma's own wallpaper must be transparent while wpe draws on any monitor.

        Otherwise Plasma paints its wallpaper over ours, or shows it through the
        gaps, so the desktop looks like two wallpapers.  The icons option needs
        the same thing.  ``kde_icons`` overrides the saved option, for a change
        that is not stored yet.
        """
        config = self._config()
        icons = config.engine.get("kde_icons") if kde_icons is None else kde_icons
        if icons:
            return True
        return any(config.assignment(name) for name in config.displays)

    def ensure_kde_icons(self) -> None:
        """Keep Plasma's wallpaper transparent exactly while wpe needs it to be.

        Plasma may not accept requests right after login, so a failure is retried
        every 15 seconds.  When nothing needs it any more, the saved Plasma
        wallpaper is restored.
        """
        if not engine_mod.detect_session().is_kde:
            return
        config = self._config()
        wanted = self._kde_wanted()
        if wanted == ("kde_backup" in config.data):
            return
        now = time.monotonic()
        if now < self._kde_retry_at:
            return
        self._kde_retry_at = now + KDE_RETRY_SECONDS
        error = self._apply_kde(wanted)
        if error:
            LOG.info("KDE wallpaper handling is waiting for plasmashell: %s", error)
            return
        config.save()
        LOG.info("KDE Plasma wallpaper %s", "hidden" if wanted else "restored")
        self._reconcile("KDE Plasma wallpaper changed")

    def apply_kde_icons(self, enable: bool) -> str | None:
        """Turn the KDE icons workaround on or off. Returns an error text or None."""
        config = self._config()
        if not engine_mod.detect_session().is_kde:
            return "Это работает только в KDE Plasma." if enable else None
        backup = config.data.get("kde_backup")
        backup = backup if isinstance(backup, dict) else {}
        if enable:
            merged = kde_mod.make_transparent(backup)
            if merged is None:
                return (
                    "Не удалось связаться с plasmashell (нужна команда gdbus и запущенный Plasma). "
                    "Настройка не применена."
                )
            config.data["kde_backup"] = merged
            return None
        if backup and not kde_mod.restore(backup):
            return "Не удалось вернуть обои Plasma; настройки сохранены, повторите позже."
        config.data.pop("kde_backup", None)
        return None

    # ------------------------------------------------------------------
    # GNOME desktop icons

    def ensure_desktop_icons(self) -> dict | None:
        """Make sure a GNOME desktop-icons extension is active (if wanted)."""
        config = self._config()
        if not config.engine.get("desktop_icons", True):
            return None
        try:
            if not engine_mod.detect_session().is_gnome:
                return None
            result = icons_mod.ensure_enabled()
        except (OSError, subprocess.SubprocessError, ValueError, KeyError):
            LOG.exception("Cannot check the desktop icons extension")
            return None
        if result.get("action") == "enabled":
            LOG.info("Enabled desktop icons extension %s", result.get("target"))
        elif result.get("action") == "missing":
            LOG.warning("No desktop icons extension is enabled; run `wallora icons`")
        return result
