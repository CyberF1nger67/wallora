"""Desktop icons on KDE Plasma (experimental).

On Plasma the icons are drawn by plasmashell's desktop surface, which also
paints Plasma's own wallpaper.  The renderer's layer-shell surface in the
``bottom`` layer sits *above* that surface and therefore hides the icons.

The workaround used here: put the renderer into the ``background`` layer (below
plasmashell) and make Plasma's own wallpaper fully transparent, so the icons
are drawn over our wallpaper.  The previous Plasma wallpaper settings are saved
and restored when the option is turned off.
"""

from __future__ import annotations

import ast
import json
import re
import shutil
import subprocess

DEFAULT_COLOR = "29,153,243"
TRANSPARENT = "0,0,0,0"
_PLUGIN = re.compile(r"^[A-Za-z0-9_.\-]+$")
_COLOR = re.compile(r"^[0-9, ]+$")

_ENABLE_SCRIPT = """
var out = {};
desktops().forEach(function (d) {
  var group = ["Wallpaper", "org.kde.color", "General"];
  d.currentConfigGroup = group;
  var info = {plugin: String(d.wallpaperPlugin), color: String(d.readConfig("Color", ""))};
  out[d.id] = info;
  d.wallpaperPlugin = "org.kde.color";
  d.currentConfigGroup = group;
  d.writeConfig("Color", "%s");
});
print(JSON.stringify(out));
""" % TRANSPARENT

_RESTORE_SCRIPT = """
var saved = %s;
desktops().forEach(function (d) {
  var info = saved[String(d.id)];
  if (!info) return;
  if (info.color) {
    d.currentConfigGroup = ["Wallpaper", "org.kde.color", "General"];
    d.writeConfig("Color", info.color);
  }
  if (info.plugin) d.wallpaperPlugin = info.plugin;
});
print("ok");
"""


def available() -> bool:
    return shutil.which("gdbus") is not None


def evaluate(script: str) -> str | None:
    """Run a Plasma scripting snippet in plasmashell; None if it is unreachable."""
    if not available():
        return None
    try:
        result = subprocess.run(
            [
                "gdbus", "call", "--session", "--dest", "org.kde.plasmashell",
                "--object-path", "/PlasmaShell",
                "--method", "org.kde.PlasmaShell.evaluateScript", script,
            ],
            capture_output=True, text=True, timeout=10, check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode != 0:
        return None
    try:
        value = ast.literal_eval(result.stdout.strip())
        return str(value[0]) if isinstance(value, tuple) else str(value)
    except (ValueError, SyntaxError, IndexError):
        return result.stdout.strip()


def make_transparent(backup: dict | None = None) -> dict | None:
    """Make Plasma's wallpaper transparent. Returns the (merged) backup, or None on failure."""
    out = evaluate(_ENABLE_SCRIPT)
    if out is None:
        return None
    try:
        found = json.loads(out)
    except ValueError:
        return None
    if not isinstance(found, dict):
        return None
    merged = dict(backup or {})
    for key, info in found.items():
        if key in merged or not isinstance(info, dict):
            continue
        plugin = str(info.get("plugin") or "")
        color = str(info.get("color") or "").replace(" ", "")
        if plugin == "org.kde.color" and color == TRANSPARENT:
            continue  # already transparent, nothing real to restore
        merged[str(key)] = {"plugin": plugin, "color": color}
    return merged


def restore(backup: dict) -> bool:
    """Put the saved Plasma wallpaper settings back."""
    clean: dict[str, dict] = {}
    for key, info in (backup or {}).items():
        if not isinstance(info, dict) or not str(key).isdigit():
            continue
        plugin = str(info.get("plugin") or "")
        color = str(info.get("color") or "")
        if plugin and not _PLUGIN.match(plugin):
            continue
        if color and not _COLOR.match(color):
            color = ""
        if plugin == "org.kde.color" and not color:
            color = DEFAULT_COLOR
        clean[str(key)] = {"plugin": plugin, "color": color}
    if not clean:
        return True
    return evaluate(_RESTORE_SCRIPT % json.dumps(clean)) is not None
