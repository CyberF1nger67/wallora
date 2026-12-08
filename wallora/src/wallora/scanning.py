"""Hardware and Steam scans, and the catalogue refresh they trigger."""

from __future__ import annotations

import copy
import time
from . import displays as displays_mod
from . import steam as steam_mod
from .catalog import Catalog, catalogue_signature


def _fingerprint_displays(items: list[displays_mod.Display]) -> tuple:
    return tuple(
        (d.name, d.x, d.y, d.width, d.height, d.scale, d.primary) for d in items
    )


class ScanMixin:
    """Mixin: its methods run on the Daemon instance."""

    def _collect_scans(self) -> dict:
        """Run the slow hardware/Steam scans that are due. Called WITHOUT self.lock.

        Scanning spawns helper commands, reads the Steam library and re-reads
        Workshop metadata, which can take seconds.  Doing it under the lock would
        block every IPC command meanwhile, so the results are handed to the
        locked part of tick() as ready-made values.
        """
        scans: dict = {}
        now = time.monotonic()
        if now - self._last_display_scan >= 5:
            scans["displays"] = displays_mod.detect()
        if now - self._last_steam_scan >= 15:
            state = steam_mod.discover()
            scans["steam"] = state
            if catalogue_signature(state) != self._last_catalog_signature:
                scans["catalog"] = self._shadow_catalog(state)
        return scans


    def _shadow_catalog(self, state) -> Catalog:
        """A copy of the catalogue refreshed for *state*, ready to swap in atomically."""
        shadow = copy.copy(self.catalog)
        shadow._known = dict(self.catalog._known)
        shadow._updating = set(self.catalog._updating)
        shadow.refresh(state)
        return shadow


    def _refresh_steam(self, force: bool = False, state=None, catalog=None) -> bool:
        now = time.monotonic()
        if state is None:
            if not force and now - self._last_steam_scan < 15:
                return False
            state = steam_mod.discover()
        self._last_steam_scan = now
        changed = (
            set(state.installed) != set(self.steam.installed)
            or state.subscription_count != self.steam.subscription_count
            or state.engine != self.steam.engine
        )
        self.steam = state
        signature = catalogue_signature(state)
        # Re-reading every project.json costs real time on a big library, so the
        # catalogue is rebuilt only when Steam's state or the folders moved.
        if catalog is not None:
            self.catalog = catalog
        elif force or changed or signature != self._last_catalog_signature:
            self.catalog.refresh(state)
        self._last_catalog_signature = signature
        return changed


    def _refresh_displays(self, force: bool = False, current=None) -> bool:
        now = time.monotonic()
        if current is None:
            if not force and now - self._last_display_scan < 5:
                return False
            current = displays_mod.detect()
        self._last_display_scan = now
        signature = _fingerprint_displays(current)
        if signature != self._display_signature or force:
            self.displays = current
            self._display_signature = signature
            return True
        self.displays = current
        return False
