"""Desktop icons on GNOME.

GNOME Shell does not draw desktop icons itself.  They come from an extension
(Desktop Icons NG "DING" or its GTK4 port).  The wallpaper window lives in the
desktop layer below normal windows, so icons drawn by such an extension stay
visible above it - but only if the extension is installed *and enabled*.

This module finds those extensions and enables an installed one.
"""

from __future__ import annotations

import shutil
import subprocess

# Substrings of known extension UUIDs, e.g. ding@rastersoft.com,
# gtk4-ding@smedius.gitlab.com, desktop-icons@csoriano.
PROVIDER_HINTS = ("ding@", "desktop-icons", "desktopicons")
OWN_UUID = "wpe-linux@local"

INSTALL_HINT = (
    "Не найдено расширение значков рабочего стола. GNOME сам их не рисует.\n"
    "Установите «Desktop Icons NG (DING)» или «Gtk4 Desktop Icons NG» через приложение\n"
    "«Extension Manager» (flatpak install flathub com.mattjakeman.ExtensionManager)\n"
    "или с https://extensions.gnome.org, затем выйдите из сессии и войдите снова\n"
    "и выполните: wpe-linux icons"
)


def _run(args: list[str]) -> str | None:
    if shutil.which("gnome-extensions") is None:
        return None
    try:
        result = subprocess.run(
            ["gnome-extensions", *args], capture_output=True, text=True, timeout=8, check=False
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return result.stdout if result.returncode == 0 else ""


def is_provider(uuid: str) -> bool:
    lowered = uuid.lower()
    return uuid != OWN_UUID and any(hint in lowered for hint in PROVIDER_HINTS)


def status() -> dict:
    """Installed icon extensions and whether one of them is enabled."""
    installed_raw = _run(["list"])
    if installed_raw is None:
        return {"tool": False, "providers": [], "enabled": False}
    enabled = {line.strip() for line in (_run(["list", "--enabled"]) or "").splitlines() if line.strip()}
    providers = [
        {"uuid": line.strip(), "enabled": line.strip() in enabled}
        for line in installed_raw.splitlines()
        if line.strip() and is_provider(line.strip())
    ]
    return {
        "tool": True,
        "providers": providers,
        "enabled": any(item["enabled"] for item in providers),
    }


def ensure_enabled() -> dict:
    """Enable an installed icon extension when none is active.

    Returns the status plus ``action``: "none", "enabled" or "missing".
    """
    info = status()
    info["action"] = "none"
    if not info["tool"] or info["enabled"]:
        return info
    if not info["providers"]:
        info["action"] = "missing"
        return info
    # Prefer the GTK4 port, which is what current GNOME releases need.
    ordered = sorted(info["providers"], key=lambda item: "gtk4" not in item["uuid"])
    target = ordered[0]["uuid"]
    if _run(["enable", target]) is not None:
        info = status()
        info["action"] = "enabled" if info["enabled"] else "missing"
        info["target"] = target
    return info
