"""Library maintenance: rescan, reload, delete wallpapers, open folders."""

from __future__ import annotations

import logging
import shutil
from pathlib import Path
from .config import Config
from .catalog import CatalogError, catalogue_signature
from .engine import EngineError
LOG = logging.getLogger("wallora.daemon")


class LibraryService:
    """Service: its methods run on the daemon core, held as self.core."""

    def __init__(self, core) -> None:
        self.core = core

    def _deletable_dir(self, entry) -> Path:
        """The wallpaper's project folder, if it is one we are allowed to delete.

        Only Workshop items and the user's own Wallpaper Engine projects can be
        removed. Built-in wallpapers and anything outside those folders are refused.
        """
        if entry.source == "default":
            raise EngineError("Встроенные обои Wallpaper Engine нельзя удалить.")
        target = Path(entry.project_dir).resolve()
        if entry.source == "workshop":
            roots = [Path(p).resolve() for p in self.core.steam.workshop_dirs]
        elif entry.source == "local":
            roots = [Path(self.core.steam.engine.user_projects).resolve()]
        else:
            roots = []
        if not any(root in target.parents for root in roots):
            raise EngineError("Удалять можно только обои из Workshop или ваши собственные проекты.")
        if not target.is_dir() or not (target / "project.json").is_file():
            raise EngineError("Папка обоев не найдена или это не проект Wallpaper Engine.")
        return target


    def delete_wallpaper(self, ref: str, confirm: bool = False) -> dict:
        """Delete a wallpaper's files. Without confirm=True this only describes what would go."""
        try:
            entry = self.core.catalog.resolve(ref)
        except CatalogError as exc:
            raise EngineError(str(exc)) from exc
        target = self._deletable_dir(entry)
        with self.core.lock:
            displays = [name for name in self.core.config.displays if self.core.config.assignment(name) == entry.ref]
        steam_note = ""
        if entry.source == "workshop" and entry.item_id:
            steam_note = (
                "Steam может скачать обои снова, пока вы подписаны на них. "
                f"Отпишитесь на странице steam://url/CommunityFilePage/{entry.item_id}"
            )
        plan = {
            "ref": entry.ref,
            "title": entry.title,
            "path": str(target),
            "displays": displays,
            "steam_note": steam_note,
        }
        if not confirm:
            return {**plan, "deleted": False}
        with self.core.lock:
            for name in displays:
                self.core.config.clear_assignment(name)
            wallpapers = self.core.config.data.get("wallpapers")
            if isinstance(wallpapers, dict):
                wallpapers.pop(entry.ref, None)
            self.core.config.save()
            self.core.reconcile("wallpaper deleted")
        try:
            shutil.rmtree(target)
        except OSError as exc:
            raise EngineError(f"Не удалось удалить {target}: {exc}") from exc
        if entry.source == "workshop" and entry.item_id:
            self.core.catalog.forget(entry.item_id)
        self.core.catalog.refresh(self.core.steam)
        LOG.info("Deleted wallpaper %s (%s)", entry.ref, target)
        return {**plan, "deleted": True}


    def rescan(self) -> dict:
        """Re-read Steam's Workshop folder and refresh the library without stopping renderers."""
        with self.core.lock:
            self.core.scanner._refresh_steam(force=True)
            self.core.catalog.refresh(self.core.steam)
            self.core._last_catalog_signature = catalogue_signature(self.core.steam)
            self.core.reconcile("Steam rescan")
            return {"rescanned": True, "installed": len(self.core.steam.installed)}


    def reload(self) -> dict:
        with self.core.lock:
            self.core.config = Config.load(self.core.config_path)
            self.core.scanner._refresh_steam(force=True)
            self.core.scanner._refresh_displays(force=True)
            for proc in self.core.processes.values():
                proc.stop()
            self.core.processes.clear()
            self.core.specs.clear()
            self.core.errors.clear()
            self.core.reconcile("reload")
            return {"reloaded": True, "displays": len(self.core.displays)}


    def open_downloads(self) -> dict:
        if shutil.which("steam"):
            try:
                import subprocess

                subprocess.Popen(
                    ["steam", "steam://open/downloads"],
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    start_new_session=True,
                )
                return {"opened": True, "missing": len(self.core.steam.missing)}
            except OSError as exc:
                raise EngineError(str(exc)) from exc
        raise EngineError("The steam command was not found")
