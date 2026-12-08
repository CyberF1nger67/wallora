"""Steam library and Workshop discovery.

Nothing is copied or re-downloaded.  The bridge reads Steam's own library
metadata and hands the original Workshop directories to the renderer.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from . import WORKSHOP_APP_ID
from . import vdf


APP_DIRECTORY = "wallpaper_engine"


@dataclass
class EngineInstall:
    root: Path
    assets: Path
    projects: Path
    distribution: Path

    @property
    def default_projects(self) -> Path:
        return self.projects / "defaultprojects"

    @property
    def user_projects(self) -> Path:
        return self.projects / "myprojects"

    def to_dict(self) -> dict:
        return {
            "root": str(self.root),
            "assets": str(self.assets),
            "projects": str(self.projects),
            "default_projects": str(self.default_projects),
            "user_projects": str(self.user_projects),
        }


@dataclass
class WorkshopItem:
    app_id: str
    item_id: str
    path: Path | None
    title: str | None = None
    subscribed: bool = True
    installed: bool = True
    disabled: bool = False
    size: int = 0
    time_updated: int = 0
    manifest: str | None = None

    def to_dict(self) -> dict:
        return {
            "app_id": self.app_id,
            "id": self.item_id,
            "path": str(self.path) if self.path else None,
            "title": self.title,
            "subscribed": self.subscribed,
            "installed": self.installed,
            "disabled": self.disabled,
            "size": self.size,
            "time_updated": self.time_updated,
            "manifest": self.manifest,
        }


@dataclass
class SteamState:
    roots: list[Path] = field(default_factory=list)
    libraries: list[Path] = field(default_factory=list)
    engine: EngineInstall | None = None
    workshop_dirs: list[Path] = field(default_factory=list)
    installed: dict[str, Path] = field(default_factory=dict)
    subscribed: set[str] = field(default_factory=set)
    items: dict[str, WorkshopItem] = field(default_factory=dict)
    accounts: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def missing(self) -> set[str]:
        return {item_id for item_id in self.subscribed if item_id not in self.installed}

    @property
    def installed_count(self) -> int:
        return len(self.installed)

    @property
    def subscription_count(self) -> int:
        return len(self.subscribed)


    def to_dict(self) -> dict:
        return {
            "roots": [str(p) for p in self.roots],
            "libraries": [str(p) for p in self.libraries],
            "engine": self.engine.to_dict() if self.engine else None,
            "workshop_dirs": [str(p) for p in self.workshop_dirs],
            "installed_count": self.installed_count,
            "subscription_count": self.subscription_count,
            "missing_count": len(self.missing),
            "missing_ids": sorted(self.missing, key=_id_sort_key)[:500],
            "accounts": self.accounts,
            "warnings": self.warnings,
        }


def _id_sort_key(value: str) -> tuple[int, str]:
    return (0, value.zfill(20)) if value.isdigit() else (1, value)


def _dedupe_paths(paths: list[Path]) -> list[Path]:
    seen: set[str] = set()
    result: list[Path] = []
    for path in paths:
        try:
            key = str(path.resolve())
        except OSError:
            key = str(path)
        if key in seen:
            continue
        seen.add(key)
        result.append(path)
    return result


def candidate_roots() -> list[Path]:
    roots: list[Path] = []
    for env_name in ("WPE_STEAM_ROOT", "STEAM_ROOT"):
        value = os.environ.get(env_name)
        if value:
            roots.extend(Path(p).expanduser() for p in value.split(os.pathsep) if p)
    home = Path.home()
    roots.extend(
        [
            home / ".steam/steam",
            home / ".steam/root",
            home / ".local/share/Steam",
            home / ".var/app/com.valvesoftware.Steam/.local/share/Steam",
            home / "snap/steam/common/.local/share/Steam",
            home / ".flatpak/Steam/.local/share/Steam",
        ]
    )
    existing = [p for p in roots if (p / "steamapps").is_dir() or (p / "config").is_dir()]
    return _dedupe_paths(existing)


# ---------------------------------------------------------------------------
# library folders

def _library_paths_from_file(path: Path) -> list[Path]:
    try:
        data = vdf.load(path)
    except (OSError, vdf.VDFError):
        return []
    container = data.get("libraryfolders") or data.get("LibraryFolders") or data
    result: list[Path] = []
    if isinstance(container, dict):
        for key, value in container.items():
            if isinstance(value, dict):
                candidate = value.get("path") or value.get("Path")
                if candidate:
                    result.append(Path(candidate).expanduser())
            elif key.isdigit() and isinstance(value, str):
                # Very old Steam clients used a list of paths.
                result.append(Path(value).expanduser())
    return result


def discover_libraries(roots: list[Path]) -> list[Path]:
    libraries: list[Path] = []
    for root in roots:
        libraries.append(root)
        seen_files = {
            root / "steamapps/libraryfolders.vdf",
            root / "config/libraryfolders.vdf",
        }
        for manifest in seen_files:
            if manifest.is_file():
                libraries.extend(_library_paths_from_file(manifest))
    # A library is only useful if it has a steamapps directory.
    libraries = [p for p in libraries if (p / "steamapps").is_dir()]
    # Resolve only for dedupe purposes; keep the original (nicer) path.
    return _dedupe_paths(libraries)


def _manifest_engine(library: Path) -> EngineInstall | None:
    root = library / "steamapps/common" / APP_DIRECTORY
    if not root.is_dir():
        return None
    assets = root / "assets"
    projects = root / "projects"
    distribution = root / "distribution"
    if not assets.is_dir():
        # Some stripped installs only ship distribution/; the renderer then
        # cannot run scene wallpapers.  Keep the install but report it.
        assets = root / "distribution/bin"
    return EngineInstall(
        root=root,
        assets=assets,
        projects=projects,
        distribution=distribution,
    )


# ---------------------------------------------------------------------------
# Workshop state

def _parse_appworkshop(path: Path) -> dict:
    try:
        return vdf.load(path)
    except (OSError, vdf.VDFError):
        return {}


def _parse_subscriptions_file(path: Path) -> set[str]:
    try:
        data = vdf.load(path)
    except (OSError, vdf.VDFError):
        return set()
    result: set[str] = set()
    container = data.get("subscribedfiles") or data.get("SubscribedFiles") or data
    if isinstance(container, dict):
        for key, value in container.items():
            if isinstance(value, dict):
                item_id = value.get("publishedfileid") or value.get("publishedFileId")
                if item_id and str(value.get("disabled_locally", "0")) not in {"1", "true", "True"}:
                    result.add(str(item_id))
            elif key.isdigit() and isinstance(value, str) and value.isdigit() and len(value) > 5:
                result.add(value)
    return result


def _parse_accounts(root: Path) -> list[str]:
    userdata = root / "userdata"
    if not userdata.is_dir():
        return []
    result = []
    for entry in userdata.iterdir():
        if entry.is_dir() and re.fullmatch(r"\d{1,20}", entry.name):
            result.append(entry.name)
    return sorted(set(result))


def discover(roots: list[Path] | None = None) -> SteamState:
    roots = candidate_roots() if roots is None else _dedupe_paths(roots)
    state = SteamState(roots=list(roots))
    state.libraries = discover_libraries(roots)

    for library in state.libraries:
        engine = _manifest_engine(library)
        if engine and (state.engine is None or engine.assets.is_dir()):
            state.engine = engine
        content = library / "steamapps/workshop/content" / WORKSHOP_APP_ID
        if content.is_dir():
            state.workshop_dirs.append(content)
        for account in _parse_accounts(library):
            if account not in state.accounts:
                state.accounts.append(account)

    if state.engine is None:
        state.warnings.append(
            "Wallpaper Engine is not installed in any detected Steam library. "
            "Install it from Steam first."
        )
    elif not (state.engine.assets / "shaders").is_dir():
        state.warnings.append(
            f"The Wallpaper Engine assets directory looks incomplete: {state.engine.assets}"
        )

    # Installed Workshop content.
    for content_dir in state.workshop_dirs:
        try:
            entries = sorted(content_dir.iterdir())
        except OSError as exc:
            state.warnings.append(f"Cannot read {content_dir}: {exc}")
            continue
        for entry in entries:
            if not entry.is_dir():
                continue
            item_id = entry.name
            state.installed[item_id] = entry

    # Steam's authoritative installed/metadata list.
    installed_meta: dict[str, dict] = {}
    details_meta: dict[str, dict] = {}
    acf_paths = [lib / "steamapps/workshop" / f"appworkshop_{WORKSHOP_APP_ID}.acf" for lib in state.libraries]
    for acf in acf_paths:
        if not acf.is_file():
            continue
        data = _parse_appworkshop(acf)
        container = data.get("AppWorkshop", data)
        if not isinstance(container, dict):
            continue
        installed = container.get("WorkshopItemsInstalled")
        details = container.get("WorkshopItemDetails")
        if isinstance(installed, dict):
            for item_id, meta in installed.items():
                if str(item_id).isdigit() and isinstance(meta, dict):
                    installed_meta[str(item_id)] = meta
                    # The directory can disappear while Steam updates it.
                    candidate = None
                    for content_dir in state.workshop_dirs:
                        maybe = content_dir / str(item_id)
                        if maybe.is_dir():
                            candidate = maybe
                            break
                    if candidate:
                        state.installed[str(item_id)] = candidate
        if isinstance(details, dict):
            for item_id, meta in details.items():
                if str(item_id).isdigit() and isinstance(meta, dict):
                    details_meta[str(item_id)] = meta
        # The ACF may live in a library whose content dir was not found.
        content = acf.parent / "content" / WORKSHOP_APP_ID
        if content.is_dir() and content not in state.workshop_dirs:
            state.workshop_dirs.append(content)

    # Subscriptions come from both the app ACF and the per-user ugc file.
    for item_id, meta in details_meta.items():
        disabled = str(meta.get("disabled_locally", "0")) in {"1", "true", "True"}
        if not disabled:
            state.subscribed.add(item_id)
    for item_id, meta in installed_meta.items():
        disabled = str(meta.get("disabled_locally", "0")) in {"1", "true", "True"}
        if not disabled:
            state.subscribed.add(item_id)
    for root in roots:
        userdata = root / "userdata"
        if not userdata.is_dir():
            continue
        try:
            accounts = [p for p in userdata.iterdir() if p.is_dir() and p.name.isdigit()]
        except OSError:
            continue
        for account in accounts:
            sub_file = account / "ugc" / f"{WORKSHOP_APP_ID}_subscriptions.vdf"
            if sub_file.is_file():
                state.subscribed.update(_parse_subscriptions_file(sub_file))

    all_ids = set(state.installed) | state.subscribed | set(details_meta) | set(installed_meta)
    for item_id in all_ids:
        details = details_meta.get(item_id, {})
        installed = installed_meta.get(item_id, {})
        state.items[item_id] = WorkshopItem(
            app_id=WORKSHOP_APP_ID,
            item_id=item_id,
            path=state.installed.get(item_id),
            subscribed=item_id in state.subscribed,
            installed=item_id in state.installed,
            disabled=str(details.get("disabled_locally", "0")) in {"1", "true", "True"},
            size=int(installed.get("size", 0) or 0),
            time_updated=int(installed.get("timeupdated", details.get("timeupdated", 0)) or 0),
            manifest=installed.get("manifest") or details.get("manifest"),
        )

    if not state.workshop_dirs:
        state.warnings.append(
            "No Steam Workshop content directory for Wallpaper Engine was found."
        )
    if state.subscribed and not state.installed:
        state.warnings.append(
            "You have Workshop subscriptions, but Steam has not downloaded any content yet. "
            "Open Steam -> Downloads (or launch Wallpaper Engine once) to let Steam sync them."
        )
    return state


def workshop_download_hint(state: SteamState) -> str:
    if not state.missing:
        return "All subscribed Workshop items are downloaded."
    return (
        f"{len(state.missing)} subscribed item(s) are not downloaded. "
        "Steam downloads Workshop content in the background (Steam -> Downloads). "
        "If it is stalled, launch Wallpaper Engine once from Steam, or open "
        "steam://open/downloads in your browser/Steam client."
    )
