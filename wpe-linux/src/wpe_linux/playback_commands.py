"""Start, stop, pause and restart renderers, and apply wallpapers to displays."""

from __future__ import annotations

import logging
from . import displays as displays_mod
from . import engine as engine_mod
from .engine import EngineError
LOG = logging.getLogger("wpe-linux.daemon")


class PlaybackMixin:
    """Mixin: its methods run on the Daemon instance."""

    def _selected_displays(self, display: str | None) -> list[displays_mod.Display]:
        if not self.displays:
            self.displays = displays_mod.detect()
        if not self.displays:
            raise EngineError("No connected displays were detected.")
        if display in (None, "", "all", "*"):
            return list(self.displays)
        match = displays_mod.match_display(self.displays, display)
        if match is None:
            names = ", ".join(d.name for d in self.displays)
            raise EngineError(f"Unknown display {display!r}. Connected: {names}")
        return [match]


    def apply(self, display: str | None, ref: str, overrides: dict | None = None) -> dict:
        with self.lock:
            self._refresh_displays(force=True)
            targets = self._selected_displays(display)
            entry = self.catalog.resolve(ref)
            if not entry.supported:
                raise EngineError(
                    f"{entry.title!r} is a {entry.type!r} wallpaper. "
                    "The native renderer supports scene, video and web wallpapers."
                )
            # Validate that the engine can actually start before persisting.
            for target in targets:
                settings = self.config.effective(target.name)
                if overrides:
                    for key, value in overrides.items():
                        if value is not None:
                            settings[key] = value
                engine_mod.build_spec(entry, target, settings, self.config, self.steam)
            # Overrides belong to the wallpaper, not the monitor, so they are
            # stored under the wallpaper and follow it to any display.
            if overrides:
                self.config.update_wallpaper_settings(entry.ref, overrides)
            for target in targets:
                LOG.info("assign %s -> %s (apply)", target.name, entry.ref)
                self.config.set_assignment(target.name, entry.ref)
                self.errors.pop(target.name, None)
                self._restart_at.pop(target.name, None)
                # Do not kill the running renderer here: reconcile() compares
                # the new spec with the running one.  Identical wallpaper and
                # settings -> left untouched (no reopening); different ->
                # the old renderer is stopped and the new one started.
                proc = self.processes.get(target.name)
                if proc is not None:
                    proc.restarts = 0
            self.reconcile("apply")
            return {
                "applied": entry.to_dict(),
                "displays": [t.name for t in targets],
                "errors": {t.name: self.errors.get(t.name) for t in targets if t.name in self.errors},
            }


    def clear(self, display: str | None) -> dict:
        with self.lock:
            targets = self._selected_displays(display)
            for target in targets:
                self.config.clear_assignment(target.name)
                proc = self.processes.pop(target.name, None)
                if proc:
                    proc.stop()
                self.specs.pop(target.name, None)
                self.errors.pop(target.name, None)
            return {"cleared": [t.name for t in targets]}


    def pause(self) -> dict:
        with self.lock:
            self._global_paused = True
            for process in self.processes.values():
                process.pause()
        return {"paused": True}


    def resume(self) -> dict:
        with self.lock:
            self._global_paused = False
            for process in self.processes.values():
                process.resume()
        return {"paused": False}


    def restart(self, display: str | None = None) -> dict:
        with self.lock:
            if display:
                target = displays_mod.match_display(self.displays, display)
                if target is None:
                    raise EngineError(f"Unknown display {display!r}")
                names = [target.name]
            else:
                names = list(self.processes)
            for name in names:
                proc = self.processes.pop(name, None)
                if proc:
                    proc.stop()
                self._restart_at.pop(name, None)
            self.reconcile("manual restart")
            return {"restarted": names}
