"""Hand Steam Workshop items to the Steam client so it downloads them.

The tool cannot subscribe on the user's behalf: Steam performs the download
and owns the subscription.  Used by both `wpe-linux get` and the picker.
"""

from __future__ import annotations

import re
import shutil
import subprocess

from .steam import discover as discover_steam

_ID_RE = re.compile(r"(?:[?&]id=|CommunityFilePage/|sharedfiles/filedetails/\?id=)(\d+)")


def parse_workshop_id(text: str) -> str | None:
    """Accept a bare Workshop id or a Steam Workshop link and return the id."""
    text = (text or "").strip()
    if text.isdigit():
        return text
    match = _ID_RE.search(text)
    return match.group(1) if match else None


def _steam_launchers(url: str) -> list[list[str]]:
    """Команды, которыми можно передать ссылку Steam, от самой надёжной к запасным."""
    commands: list[list[str]] = []
    if shutil.which("steam"):
        commands.append(["steam", url])
    if shutil.which("flatpak"):
        try:
            installed = subprocess.run(
                ["flatpak", "info", "com.valvesoftware.Steam"],
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                timeout=5,
            ).returncode == 0
        except (OSError, subprocess.SubprocessError):
            installed = False
        if installed:
            commands.append(["flatpak", "run", "com.valvesoftware.Steam", url])
    # Steam регистрирует обработчик steam:// при установке, это работает для любого варианта.
    for opener in ("xdg-open", "gio"):
        if shutil.which(opener):
            commands.append([opener, url] if opener == "xdg-open" else [opener, "open", url])
    return commands


def _launch_steam(url: str) -> bool:
    """Открывает ссылку в клиенте Steam; пробует варианты, пока один не запустится."""
    for command in _steam_launchers(url):
        try:
            subprocess.Popen(
                command,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            return True
        except OSError:
            continue
    return False


def open_workshop_item(text: str) -> tuple[bool, str]:
    """Open the item in Steam. Returns (ok, message for the user)."""
    item_id = parse_workshop_id(text)
    if item_id is None:
        return False, "Не удалось найти id. Вставьте id Workshop или ссылку вида steamcommunity.com/sharedfiles/filedetails/?id=…"
    steam = discover_steam()
    if item_id in steam.installed:
        return True, f"Уже установлено: {item_id}. Выберите его в списке."
    if item_id in steam.subscribed:
        return True, f"Вы уже подписаны на {item_id}; Steam скачивает его."
    url = f"steam://url/CommunityFilePage/{item_id}"
    if not _launch_steam(url):
        return False, ("Не удалось запустить Steam. Установите Steam (обычный или Flatpak) "
                       f"или откройте ссылку вручную: {url}")
    return True, f"Открыл {item_id} в Steam. Нажмите «Подписаться» — Steam скачает обои сам."
