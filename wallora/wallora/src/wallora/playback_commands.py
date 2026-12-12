"""Start, stop, pause and restart renderers, and apply wallpapers to displays."""

from __future__ import annotations

import logging
from . import displays as displays_mod
from . import engine as engine_mod
from .engine import EngineError
LOG = logging.getLogger("wallora.daemon")


class PlaybackService:
    """Service: its methods run on the daemon core, held as self.core."""

    def __init__(self, core) -> None:
        self.core = core

    def _selected_displays(self, display: str | None) -> list[displays_mod.Display]:
        if not self.core.displays:
            self.core.displays = displays_mod.detect()
        if not self.core.displays:
            raise EngineError("No connected displays were detected.")
        if display in (None, "", "all", "*"):
            return list(self.core.displays)
        match = displays_mod.match_display(self.core.displays, display)
        if match is None:
            names = ", ".join(d.name for d in self.core.displays)
            raise EngineError(f"Unknown display {display!r}. Connected: {names}")
        return [match]


    def apply(self, display: str | None, ref: str, overrides: dict | None = None) -> dict:
        with self.core.lock:
            self.core.scanner._refresh_displays(force=True)
            targets = self._selected_displays(display)
            entry = self.core.catalog.resolve(ref)
            if not entry.supported:
                raise EngineError(
                    f"{entry.title!r} is a {entry.type!r} wallpaper. "
                    "The native renderer supports scene, video and web wallpapers."
                )
            # Validate that the engine can actually start before persisting.
            for target in targets:
                settings = self.core.config.effective(target.name)
                if overrides:
                    for key, value in overrides.items():
                        if value is not None:
                            settings[key] = value
                engine_mod.build_spec(entry, target, settings, self.core.config, self.core.steam)
            # Overrides belong to the wallpaper, not the monitor, so they are
            # stored under the wallpaper and follow it to any display.
            if overrides:
                self.core.config.update_wallpaper_settings(entry.ref, overrides)
            for target in targets:
                LOG.info("assign %s -> %s (apply)", target.name, entry.ref)
                self.core.config.set_assignment(target.name, entry.ref)
                self.core.errors.pop(target.name, None)
                self.core._restart_at.pop(target.name, None)
                # Do not kill the running renderer here: reconcile() compares
                # the new spec with the running one.  Identical wallpaper and
                # settings -> left untouched (no reopening); different ->
                # the old renderer is stopped and the new one started.
                proc = self.core.processes.get(target.name)
                if proc is not None:
                    proc.restarts = 0
            self.core.reconcile("apply")
            return {
                "applied": entry.to_dict(),
                "displays": [t.name for t in targets],
                "errors": {t.name: self.core.errors.get(t.name) for t in targets if t.name in self.core.errors},
            }


    def clear(self, display: str | None) -> dict:
        with self.core.lock:
            targets = self._selected_displays(display)
            for target in targets:
                self.core.config.clear_assignment(target.name)
                proc = self.core.processes.pop(target.name, None)
                if proc:
                    proc.stop()
                self.core.specs.pop(target.name, None)
                self.core.errors.pop(target.name, None)
            return {"cleared": [t.name for t in targets]}


    def pause(self) -> dict:
        with self.core.lock:
            self.core._global_paused = True
            for process in self.core.processes.values():
                process.pause()
        return {"paused": True}


    def resume(self) -> dict:
        with self.core.lock:
            self.core._global_paused = False
            for process in self.core.processes.values():
                process.resume()
        return {"paused": False}


    def restart(self, display: str | None = None) -> dict:
        with self.core.lock:
            if display:
                target = displays_mod.match_display(self.core.displays, display)
                if target is None:
                    raise EngineError(f"Unknown display {display!r}")
                names = [target.name]
            else:
                names = list(self.core.processes)
            for name in names:
                proc = self.core.processes.pop(name, None)
                if proc:
                    proc.stop()
                self.core._restart_at.pop(name, None)
            self.core.reconcile("manual restart")
            return {"restarted": names}
