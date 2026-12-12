"""Browse Wallpaper Engine Workshop wallpapers, like the in-game store.

Listings come from Steam's Web API (IPublishedFileService/QueryFiles), which
needs a free Steam Web API key from https://steamcommunity.com/dev/apikey.
The key is read from the environment (WPE_STEAM_API_KEY) or from a file
``steam_api_key`` next to the config.  Downloading an item is still done by the
Steam client: see workshop.open_workshop_item.
"""

from __future__ import annotations

import json
import logging
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from . import paths
from .errors import WpeError

LOG = logging.getLogger("wallora.store")

WORKSHOP_APP_ID = "431960"
QUERY_URL = "https://api.steampowered.com/IPublishedFileService/QueryFiles/v1/"
API_KEY_URL = "https://steamcommunity.com/dev/apikey"

# QueryFiles query_type values: 12 = ranked by trend, 1 = by publication date,
# 0 = ranked by vote.
SORTS = [
    ("trend", "Популярные сейчас", 12),
    ("recent", "Новые", 1),
    ("top", "Лучшие по оценкам", 0),
]


# Workshop type tags (Wallpaper Engine sets one of these on every item).
TYPE_TAGS = [
    ("any", "Любой тип", None),
    ("scene", "Сцены", "Scene"),
    ("video", "Видео", "Video"),
    ("web", "Веб", "Web"),
    ("app", "Приложения", "Application"),
]
# Genre tags as shown on the Workshop site.  Check the exact spelling against the
# tag list on steamcommunity.com/workshop if Steam returns no results for one.
GENRE_TAGS = [
    "Anime", "Abstract", "Animal", "Cartoon", "CGI", "Cyberpunk", "Fantasy", "Game",
    "Landscape", "Medieval", "Music", "Nature", "Pixel art", "Retro", "Sci-Fi",
    "Space", "Sports", "Technology", "Vehicle", "Relaxing",
]
# Period for "popular now" (the trend query uses `days`).
PERIODS = [
    ("all", "Всё время", None),
    ("week", "Неделя", 7),
    ("month", "Месяц", 30),
    ("year", "Год", 365),
]
MATURE_TAG = "Mature"


class StoreError(WpeError):
    pass


def api_key() -> str | None:
    key = (os.environ.get("WPE_STEAM_API_KEY") or "").strip()
    if key:
        return key
    try:
        text = (paths.config_file().parent / "steam_api_key").read_text(encoding="utf-8").strip()
    except OSError:
        return None
    return text or None


_KEY_RE = re.compile(r"^[0-9A-Fa-f]{32}$")


def key_file() -> Path:
    """Where the key pasted in the app is stored (next to config.json, readable only by you)."""
    return paths.config_file().parent / "steam_api_key"


def has_saved_key() -> bool:
    return key_file().is_file()


def key_from_environment() -> bool:
    return bool((os.environ.get("WPE_STEAM_API_KEY") or "").strip())


def normalize_api_key(text: str | None) -> str:
    key = (text or "").strip()
    if not _KEY_RE.match(key):
        raise StoreError("Ключ Steam Web API состоит из 32 символов: цифры 0–9 и буквы A–F.")
    return key


def save_api_key(text: str | None) -> Path:
    key = normalize_api_key(text)
    path = key_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(key + "\n", encoding="utf-8")
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)
    return path


def key_hint() -> str | None:
    """Last four characters of the saved key: the key itself is not shown in windows."""
    if not has_saved_key():
        return None
    try:
        text = key_file().read_text(encoding="utf-8").strip()
    except OSError:
        return None
    return text[-4:] if _KEY_RE.match(text) else None


def verify_api_key(text: str | None = None, timeout: float = 15.0) -> None:
    """Checks the key with one short request to Steam.

    If no text is given, the saved key (or the environment variable) is checked.
    On failure it raises StoreError with a clear explanation.
    """
    if text is not None and text.strip():
        key = normalize_api_key(text)
    else:
        key = api_key()
    if not key:
        raise StoreError("Ключ не задан.")
    url = build_query_url(key, "", "recent", 1, per_page=1)
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            data = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403):
            raise StoreError(
                "Steam не принял этот ключ. Проверьте, что скопировали его целиком "
                "со страницы steamcommunity.com/dev/apikey."
            ) from exc
        raise StoreError(f"Steam ответил ошибкой {exc.code}.") from exc
    except (OSError, ValueError) as exc:
        raise StoreError(f"Нет связи со Steam: {exc}") from exc
    if not isinstance(data, dict) or "response" not in data:
        raise StoreError("Steam вернул непонятный ответ.")


def delete_api_key() -> bool:
    try:
        key_file().unlink()
    except FileNotFoundError:
        return False
    return True


def sort_query_type(sort: str) -> int:
    for key, _label, query_type in SORTS:
        if key == sort:
            return query_type
    return SORTS[0][2]


def build_query_url(
    key: str,
    search: str,
    sort: str,
    page: int,
    per_page: int = 24,
    *,
    type_tag: str | None = None,
    genres: tuple[str, ...] | list[str] = (),
    exclude_mature: bool = False,
    days: int | None = None,
) -> str:
    """Build a QueryFiles URL.  Selected tags must all match (AND), as Steam's match_all_tags."""
    params: dict[str, Any] = {
        "key": key,
        "appid": WORKSHOP_APP_ID,
        "query_type": sort_query_type(sort),
        "page": max(1, int(page)),
        "numperpage": per_page,
        "return_previews": "true",
        "return_tags": "true",
    }
    if search.strip():
        params["search_text"] = search.strip()
    required = ([type_tag] if type_tag else []) + list(genres)
    for index, tag in enumerate(required):
        params[f"requiredtags[{index}]"] = tag
    if required:
        params["match_all_tags"] = "true"
    if exclude_mature:
        params["excludedtags[0]"] = MATURE_TAG
    if days and sort == "trend":
        params["days"] = int(days)
    return QUERY_URL + "?" + urllib.parse.urlencode(params)


def parse_query_response(data: dict[str, Any]) -> list[dict[str, Any]]:
    """Turn a QueryFiles JSON answer into simple items for the UI."""
    details = (data.get("response") or {}).get("publishedfiledetails") or []
    items: list[dict[str, Any]] = []
    for entry in details:
        if not isinstance(entry, dict):
            continue
        item_id = str(entry.get("publishedfileid") or "")
        if not item_id:
            continue
        items.append({
            "id": item_id,
            "title": str(entry.get("title") or f"Item {item_id}"),
            "preview": entry.get("preview_url") or "",
            "subscriptions": int(entry.get("subscriptions") or 0),
            "tags": [t.get("tag", "") for t in entry.get("tags") or [] if isinstance(t, dict)],
        })
    return items


def fetch_page(
    key: str,
    search: str,
    sort: str,
    page: int,
    timeout: float = 15.0,
    **filters: Any,
) -> list[dict[str, Any]]:
    url = build_query_url(key, search, sort, page, **filters)
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            data = json.loads(response.read().decode("utf-8"))
    except (OSError, ValueError) as exc:
        raise StoreError(f"Не удалось загрузить список Workshop: {exc}") from exc
    return parse_query_response(data)


def cache_dir() -> Path:
    path = paths.config_file().parent / "store-cache"
    path.mkdir(parents=True, exist_ok=True)
    return path


def fetch_preview(item: dict[str, Any], timeout: float = 15.0) -> Path | None:
    """Download an item's thumbnail once and return the local file."""
    url = str(item.get("preview") or "")
    if not url.startswith("https://"):
        return None
    suffix = Path(urllib.parse.urlparse(url).path).suffix.lower() or ".jpg"
    target = cache_dir() / f"{item['id']}{suffix}"
    if target.exists() and target.stat().st_size > 0:
        return target
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            data = response.read(8 * 1024 * 1024)
    except OSError:
        return None
    if not data:
        return None
    target.write_bytes(data)
    return target


# Shown in the store when no Steam Web API key is saved (GTK window).
NEED_KEY_TITLE = "Нужен ключ Steam Web API"
NEED_KEY_HINT = (
    "Добавьте свой ключ в «Настройки → Steam» или нажмите «Ключ Steam» внизу. "
    "Получить его можно на steamcommunity.com/dev/apikey."
)
NEED_KEY_STATUS = "Без ключа Steam Web API магазин недоступен. Добавьте ключ в «Настройки → Steam»."


def build_filters(type_key: str, genres, period_key: str, exclude_mature: bool) -> dict[str, Any]:
    """Query filters from the store's selections; keys are the SORTS/TYPE_TAGS/PERIODS codes."""
    tag = next((t for k, _label, t in TYPE_TAGS if k == type_key), None)
    days = next((d for k, _label, d in PERIODS if k == period_key), None)
    return {
        "type_tag": tag,
        "genres": list(genres),
        "exclude_mature": bool(exclude_mature),
        "days": days,
    }


def installed_item_ids() -> set[str]:
    """Workshop item ids that are ready to use: their folder has a project.json.

    Steam creates the item's folder before it writes the files, so a bare folder is
    not enough: the store would ask the daemon to rescan too early, the item would
    be skipped, and nothing would refresh the library when the files arrived.
    Empty on any error.
    """
    from .steam import discover as discover_steam

    try:
        state = discover_steam()
        return {
            item_id
            for item_id, folder in state.installed.items()
            if (folder / "project.json").is_file()
        }
    except Exception:  # Steam may be half-written or unreadable; retried on the next poll (tests rely on any failure giving an empty set)
        LOG.debug("Cannot read installed Steam items", exc_info=True)
        return set()
