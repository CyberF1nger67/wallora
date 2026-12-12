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


class ScanService:
    """Service: its methods run on the daemon core, held as self.core."""

    def __init__(self, core) -> None:
        self.core = core

    def _collect_scans(self) -> dict:
        """Run the slow hardware/Steam scans that are due. Called WITHOUT self.core.lock.

        Scanning spawns helper commands, reads the Steam library and re-reads
        Workshop metadata, which can take seconds.  Doing it under the lock would
        block every IPC command meanwhile, so the results are handed to the
        locked part of tick() as ready-made values.
        """
        scans: dict = {}
        now = time.monotonic()
        if now - self.core._last_display_scan >= 5:
            scans["displays"] = displays_mod.detect()
        if now - self.core._last_steam_scan >= 15:
            state = steam_mod.discover()
            scans["steam"] = state
            if catalogue_signature(state) != self.core._last_catalog_signature:
                scans["catalog"] = self._shadow_catalog(state)
        return scans


    def _shadow_catalog(self, state) -> Catalog:
        """A copy of the catalogue refreshed for *state*, ready to swap in atomically."""
        shadow = copy.copy(self.core.catalog)
        shadow._known = dict(self.core.catalog._known)
        shadow._updating = set(self.core.catalog._updating)
        shadow.refresh(state)
        return shadow


    def _refresh_steam(self, force: bool = False, state=None, catalog=None) -> bool:
        now = time.monotonic()
        if state is None:
            if not force and now - self.core._last_steam_scan < 15:
                return False
            state = steam_mod.discover()
        self.core._last_steam_scan = now
        changed = (
            set(state.installed) != set(self.core.steam.installed)
            or state.subscription_count != self.core.steam.subscription_count
            or state.engine != self.core.steam.engine
        )
        self.core.steam = state
        signature = catalogue_signature(state)
        # Re-reading every project.json costs real time on a big library, so the
        # catalogue is rebuilt only when Steam's state or the folders moved.
        if catalog is not None:
            self.core.catalog = catalog
        elif force or changed or signature != self.core._last_catalog_signature:
            self.core.catalog.refresh(state)
        self.core._last_catalog_signature = signature
        return changed


    def _refresh_displays(self, force: bool = False, current=None) -> bool:
        now = time.monotonic()
        if current is None:
            if not force and now - self.core._last_display_scan < 5:
                return False
            current = displays_mod.detect()
        self.core._last_display_scan = now
        signature = _fingerprint_displays(current)
        if signature != self.core._display_signature or force:
            self.core.displays = current
            self.core._display_signature = signature
            return True
        self.core.displays = current
        return False
