"""Read-only catalogue of Wallpaper Engine projects.

The catalogue contains two kinds of entries:

* Workshop projects, addressed in place inside Steam's
  ``steamapps/workshop/content/431960`` directories.
* Local projects shipped with Wallpaper Engine or created by the user.

No wallpaper files are ever copied into a private library.  A catalogue entry
is just a reference to the directory Steam/Wallpaper Engine already owns.
"""

from __future__ import annotations

import json
import os
import random
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

from .errors import WpeError
from . import fsdates
from . import steam as steam_mod


VIDEO_SUFFIXES = {".mp4", ".webm", ".mkv", ".mov", ".avi", ".m4v", ".gif", ".gifv"}
WEB_SUFFIXES = {".html", ".htm"}
APPLICATION_SUFFIXES = {".exe", ".bat", ".cmd"}

# Steam rewrites a Workshop item in place while it updates: the folder can vanish
# or project.json can be half written for a moment.  A subscribed item keeps its
# last good entry for this long, so it stays in the library and on screen.
STICKY_SECONDS = 900.0


class CatalogError(WpeError):
    pass


class WallpaperNotFound(CatalogError):
    pass


class WallpaperNotInstalled(CatalogError):
    pass


class AmbiguousWallpaper(CatalogError):
    def __init__(self, query: str, matches: list["Wallpaper"]) -> None:
        self.query = query
        self.matches = matches
        names = "\n".join(f"  {w.ref}  {w.title} [{w.type}]" for w in matches[:20])
        super().__init__(f"'{query}' matches more than one wallpaper:\n{names}")


@dataclass
class Wallpaper:
    ref: str
    source: str  # workshop | default | local
    path: Path
    title: str
    type: str
    file: str | None = None
    item_id: str | None = None
    preview: Path | None = None
    tags: list[str] = field(default_factory=list)
    description: str = ""
    audio: bool = False
    official: bool = False
    subscribed: bool = False
    properties: dict = field(default_factory=dict)
    mtime: float = 0.0
    size: int = 0  # bytes on disk, 0 when unknown
    installed: float = 0.0  # epoch seconds: when the folder was created on disk (see fsdates)
    project_dir: Path | None = None

    def __post_init__(self) -> None:
        if self.project_dir is None:
            self.project_dir = self.path

    @property
    def supported(self) -> bool:
        return self.type in {"scene", "video", "web"}


    def to_dict(self, include_properties: bool = False) -> dict:
        result = {
            "ref": self.ref,
            "id": self.item_id,
            "source": self.source,
            "title": self.title,
            "type": self.type,
            "file": self.file,
            "path": str(self.path),
            "preview": str(self.preview) if self.preview else None,
            "tags": self.tags,
            "description": self.description,
            "audio": self.audio,
            "official": self.official,
            "subscribed": self.subscribed,
            "supported": self.supported,
            "size": self.size,
            "installed": int(self.installed),
        }
        if include_properties:
            result["properties"] = self.properties
        return result


def _tree_size(root: Path) -> int:
    """Total size of the files under root. Only stat calls: nothing is read."""
    total = 0
    for dirpath, _dirs, files in os.walk(root):
        for name in files:
            try:
                total += os.path.getsize(os.path.join(dirpath, name))
            except OSError:
                continue
    return total


def _apply_steam_facts(entry: Wallpaper, item, content_dir: Path) -> None:
    """Size and download time of a Workshop item, from Steam's manifest when it has them."""
    size = item.size if item is not None else 0
    entry.size = size if size > 0 else _tree_size(content_dir)
    if item is not None and item.time_updated > 0:
        # Fallback until the folder creation time is known: Steam's update time.
        entry.installed = float(item.time_updated)


def _apply_install_dates(entries: list[Wallpaper]) -> None:
    """Set each wallpaper's install date to its folder's creation time where the filesystem has one."""
    folders = {entry.project_dir: entry for entry in entries if entry.project_dir is not None}
    for folder, born in fsdates.birth_times(folders).items():
        if folder in folders:
            folders[folder].installed = born


def _iter_project_dirs(root: Path) -> Iterable[Path]:
    if not root.is_dir():
        return []
    try:
        return [p for p in root.iterdir() if p.is_dir() and (p / "project.json").is_file()]
    except OSError:
        return []


def _infer_type(project: dict, project_dir: Path, file_name: str | None) -> str:
    declared = str(project.get("type") or "").strip().lower()
    if declared in {"scene", "video", "web", "application"}:
        return declared
    suffix = Path(file_name or "").suffix.lower()
    if suffix in WEB_SUFFIXES:
        return "web"
    if suffix in VIDEO_SUFFIXES:
        return "video"
    if suffix in APPLICATION_SUFFIXES:
        return "application"
    if (project_dir / "scene.pkg").is_file() or (project_dir / "scene.json").is_file():
        return "scene"
    if any(p.suffix.lower() in VIDEO_SUFFIXES for p in project_dir.iterdir() if p.is_file()):
        return "video"
    if any(p.suffix.lower() in WEB_SUFFIXES for p in project_dir.iterdir() if p.is_file()):
        return "web"
    return declared or "unknown"


def _infer_file(project: dict, project_dir: Path, wallpaper_type: str) -> str | None:
    declared = project.get("file")
    if declared:
        return str(declared)
    if wallpaper_type == "scene":
        for name in ("scene.pkg", "scene.json", "gifscene.pkg"):
            if (project_dir / name).is_file():
                return name
    if wallpaper_type == "web":
        for name in ("index.html", "index.htm"):
            if (project_dir / name).is_file():
                return name
    if wallpaper_type == "video":
        for entry in sorted(project_dir.iterdir()):
            if entry.is_file() and entry.suffix.lower() in VIDEO_SUFFIXES:
                return entry.name
    if wallpaper_type == "application":
        for entry in sorted(project_dir.iterdir()):
            if entry.is_file() and entry.suffix.lower() in APPLICATION_SUFFIXES:
                return entry.name
    return None


def _normalise_tags(value) -> list[str]:
    result: list[str] = []
    if isinstance(value, list):
        for item in value:
            if isinstance(item, str):
                result.append(item)
            elif isinstance(item, dict):
                tag = item.get("name") or item.get("value") or item.get("tag")
                if tag:
                    result.append(str(tag))
    elif isinstance(value, dict):
        for key, item in value.items():
            if isinstance(item, dict):
                tag = item.get("name") or item.get("value")
                result.append(str(tag or key))
            elif isinstance(item, str):
                result.append(item)
            else:
                result.append(str(key))
    elif isinstance(value, str):
        result.append(value)
    return result


def _normalise_properties(value) -> dict:
    if not isinstance(value, dict):
        return {}
    result = {}
    for key, item in value.items():
        if not isinstance(item, dict):
            result[key] = {"value": item}
            continue
        normalised = {
            "type": item.get("type"),
            "text": item.get("text") or item.get("description"),
            "value": item.get("value"),
        }
        for extra in ("min", "max", "step", "options", "order"):
            if extra in item:
                normalised[extra] = item[extra]
        result[str(key)] = normalised
    return result


def _load_project(project_dir: Path, source: str, item_id: str | None, subscribed: bool) -> Wallpaper | None:
    project_file = project_dir / "project.json"
    try:
        raw = json.loads(project_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(raw, dict):
        return None
    general = raw.get("general") if isinstance(raw.get("general"), dict) else {}
    file_name = _infer_file(raw, project_dir, str(raw.get("type") or ""))
    wallpaper_type = _infer_type(raw, project_dir, file_name)
    preview_name = raw.get("preview") or general.get("preview")
    preview = None
    if preview_name:
        candidate = project_dir / str(preview_name)
        if candidate.is_file():
            preview = candidate
    title = str(raw.get("title") or project_dir.name)
    if item_id:
        ref = f"workshop:{item_id}"
    else:
        ref = f"project:{project_dir}"
    try:
        mtime = project_file.stat().st_mtime
    except OSError:
        mtime = 0.0
    audio = bool(general.get("supportsaudioprocessing") or raw.get("supportsaudioprocessing"))
    tags = _normalise_tags(raw.get("tags") or general.get("tags"))
    description = str(raw.get("description") or general.get("description") or "")
    return Wallpaper(
        ref=ref,
        source=source,
        path=project_dir,
        project_dir=project_dir,
        item_id=item_id,
        title=title,
        type=wallpaper_type,
        file=file_name,
        preview=preview,
        tags=tags,
        description=description,
        audio=audio,
        official=bool(raw.get("official")),
        subscribed=subscribed,
        properties=_normalise_properties(general.get("properties")),
        mtime=mtime,
        # Workshop size comes from Steam in refresh(); local projects are measured here.
        size=0 if source == "workshop" else _tree_size(project_dir),
        installed=mtime,
    )


class Catalog:
    def __init__(self, steam_state: steam_mod.SteamState | None = None) -> None:
        self.steam = steam_state or steam_mod.discover()
        self.entries: list[Wallpaper] = []
        self.by_ref: dict[str, Wallpaper] = {}
        self.by_id: dict[str, Wallpaper] = {}
        self.errors: list[str] = []
        # item_id -> (last good Workshop entry, monotonic time it was read)
        self._known: dict[str, tuple[Wallpaper, float]] = {}
        # refs served from memory because Steam is rewriting their folder
        self._updating: set[str] = set()
        self.refresh()

    @property
    def engine(self) -> steam_mod.EngineInstall | None:
        return self.steam.engine

    def refresh(self, steam_state: steam_mod.SteamState | None = None) -> None:
        if steam_state is not None:
            self.steam = steam_state
        entries: list[Wallpaper] = []
        seen_paths: set[str] = set()
        self.errors = []
        self._updating = set()
        now = time.monotonic()
        loaded_ids: set[str] = set()

        for item_id, content_dir in sorted(self.steam.installed.items()):
            entry = _load_project(content_dir, "workshop", item_id, item_id in self.steam.subscribed)
            if entry is None:
                self.errors.append(f"Cannot read Workshop project {content_dir}")
                continue
            key = str(content_dir)
            if key in seen_paths:
                continue
            seen_paths.add(key)
            _apply_steam_facts(entry, self.steam.items.get(item_id), content_dir)
            loaded_ids.add(item_id)
            self._known[item_id] = (entry, now)
            entries.append(entry)

        # Items that could not be read just now (Steam is updating them) stay
        # listed from memory while the user is still subscribed.  Unsubscribed
        # or long-missing items are dropped for real.
        for item_id, (entry, seen) in list(self._known.items()):
            if item_id in loaded_ids:
                continue
            if item_id not in self.steam.subscribed or now - seen > STICKY_SECONDS:
                del self._known[item_id]
                continue
            entries.append(entry)
            self._updating.add(entry.ref)

        # Only the user's own projects.  The built-in projects that ship with
        # Wallpaper Engine (projects/defaultprojects) are not listed.
        if self.steam.engine:
            for project_dir in _iter_project_dirs(self.steam.engine.user_projects):
                key = str(project_dir)
                if key in seen_paths:
                    continue
                seen_paths.add(key)
                entry = _load_project(project_dir, "local", None, True)
                if entry is None:
                    self.errors.append(f"Cannot read project {project_dir}")
                else:
                    entries.append(entry)

        _apply_install_dates(entries)
        entries.sort(key=lambda w: (0 if w.source == "workshop" else 1, w.title.lower(), w.ref))
        self.entries = entries
        self.by_ref = {w.ref: w for w in entries}
        self.by_id = {w.item_id: w for w in entries if w.item_id}

    def list(
        self,
        wallpaper_type: str | None = None,
        source: str | None = None,
        search: str | None = None,
        include_unsupported: bool = True,
    ) -> list[Wallpaper]:
        result = []
        needle = search.lower().strip() if search else None
        for entry in self.entries:
            if wallpaper_type and entry.type != wallpaper_type:
                continue
            if source and entry.source != source:
                continue
            if not include_unsupported and not entry.supported:
                continue
            if needle:
                haystack = " ".join(
                    [entry.title, entry.ref, entry.type, entry.description, " ".join(entry.tags)]
                ).lower()
                if needle not in haystack:
                    continue
            result.append(entry)
        return result

    def is_updating(self, ref: str) -> bool:
        """True when the entry is only held in memory while Steam rewrites it."""
        return ref in self._updating

    def forget(self, item_id: str) -> None:
        """Drop an item for good (used after the user deletes it)."""
        self._known.pop(str(item_id), None)

    def missing_items(self) -> list[steam_mod.WorkshopItem]:
        return [self.steam.items[i] for i in sorted(self.steam.missing, key=lambda x: x.zfill(20))]

    def resolve(self, query: str) -> Wallpaper:
        query = str(query).strip()
        if not query:
            raise WallpaperNotFound("Empty wallpaper reference")

        if query == "random":
            # Built-in Wallpaper Engine projects are never picked at random: they
            # would replace the user's wallpaper without the user asking for them.
            choices = [w for w in self.entries if w.supported and w.source != "default"]
            if not choices:
                raise WallpaperNotFound("No supported wallpapers of your own are installed")
            return random.choice(choices)

        if query.startswith("workshop:"):
            item_id = query.split(":", 1)[1].strip()
            return self._resolve_id(item_id)

        if query.startswith("default:"):
            name = query.split(":", 1)[1].strip()
            for entry in self.entries:
                if entry.source == "default" and entry.path.name == name:
                    return entry
            raise WallpaperNotFound(
                f"Built-in Wallpaper Engine wallpaper {name!r} is not used by wallora; choose another one"
            )

        if query.startswith("project:"):
            candidate = Path(query.split(":", 1)[1]).expanduser()
            return self._resolve_path(candidate)

        candidate = Path(query).expanduser()
        if candidate.exists():
            return self._resolve_path(candidate)

        if query.isdigit():
            return self._resolve_id(query)

        # Exact title first, then case-insensitive substring.
        exact = [w for w in self.entries if w.title == query]
        if len(exact) == 1:
            return exact[0]
        matches = [w for w in self.entries if query.lower() in w.title.lower()]
        if len(matches) == 1:
            return matches[0]
        if len(matches) > 1:
            raise AmbiguousWallpaper(query, matches)
        raise WallpaperNotFound(f"No installed wallpaper matches {query!r}")

    def _resolve_id(self, item_id: str) -> Wallpaper:
        item_id = str(item_id)
        if item_id in self.by_id:
            return self.by_id[item_id]
        if item_id in self.steam.subscribed or item_id in self.steam.items:
            raise WallpaperNotInstalled(
                f"Workshop item {item_id} is subscribed but its files are not downloaded yet.\n"
                + steam_mod.workshop_download_hint(self.steam)
            )
        raise WallpaperNotFound(f"Workshop item {item_id} is not installed or subscribed")

    def _resolve_path(self, path: Path) -> Wallpaper:
        path = path.resolve()
        if path.is_file() and path.name == "project.json":
            path = path.parent
        if not path.is_dir():
            raise WallpaperNotFound(f"{path} is not a directory")
        for entry in self.entries:
            if entry.path == path:
                return entry
        entry = _load_project(path, "local", None, True)
        if entry is None:
            raise WallpaperNotFound(f"{path} does not contain a readable project.json")
        self.entries.append(entry)
        self.by_ref[entry.ref] = entry
        return entry


def format_size(value: int) -> str:
    size = float(value)
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if size < 1024 or unit == "TiB":
            return f"{size:.1f} {unit}" if unit != "B" else f"{int(size)} B"
        size /= 1024
    return f"{value} B"


def catalogue_signature(steam_state: steam_mod.SteamState) -> tuple:
    parts = []
    for content_dir in steam_state.workshop_dirs:
        try:
            for entry in sorted(content_dir.iterdir()):
                try:
                    stat = (entry / "project.json").stat()
                    parts.append((str(entry), stat.st_mtime_ns, stat.st_size))
                except OSError:
                    parts.append((str(entry), 0, 0))
        except OSError:
            continue
    if steam_state.engine:
        try:
            for entry in sorted(steam_state.engine.user_projects.iterdir()):
                try:
                    stat = (entry / "project.json").stat()
                    parts.append((str(entry), stat.st_mtime_ns, stat.st_size))
                except OSError:
                    continue
        except OSError:
            pass
    return tuple(parts)
