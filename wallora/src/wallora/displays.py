"""Display discovery across KDE, GNOME, Niri and other Wayland compositors."""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
from dataclasses import dataclass

LOG = logging.getLogger("wallora.displays")


@dataclass(frozen=True)
class Display:
    name: str
    x: int
    y: int
    width: int
    height: int
    scale: float = 1.0
    refresh: float = 0.0
    primary: bool = False
    connected: bool = True

    @property
    def geometry(self) -> tuple[int, int, int, int]:
        return (self.x, self.y, self.width, self.height)

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "x": self.x,
            "y": self.y,
            "width": self.width,
            "height": self.height,
            "scale": self.scale,
            "refresh": round(self.refresh, 3),
            "primary": self.primary,
            "connected": self.connected,
        }


def _run(command: list[str], timeout: float = 5.0) -> str:
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return result.stdout or ""


def _desktop_names() -> str:
    return (os.environ.get("XDG_CURRENT_DESKTOP", "") + " " + os.environ.get("DESKTOP_SESSION", "")).upper()


def parse_wayland_info(text: str) -> list[Display]:
    sections = re.split(r"(?m)^interface: 'wl_output'", text)[1:]
    displays: list[Display] = []
    for section in sections:
        name_match = re.search(r"(?m)^\tname: (.+)$", section)
        if not name_match:
            continue
        name = name_match.group(1).strip()
        geom_match = re.search(r"(?m)^\tx: (-?\d+), y: (-?\d+), scale: ([0-9.]+)", section)
        x = int(geom_match.group(1)) if geom_match else 0
        y = int(geom_match.group(2)) if geom_match else 0
        scale = float(geom_match.group(3)) if geom_match else 1.0
        mode_match = re.search(
            r"(?ms)^\tmode:\n"
            r"(?:\t\t.*\n)*?"
            r"\t\twidth: (\d+) px, height: (\d+) px, refresh: ([0-9.]+) Hz,\n"
            r"\t\tflags: ([^\n]*)",
            section,
        )
        modes = re.findall(
            r"(?m)^\t\twidth: (\d+) px, height: (\d+) px, refresh: ([0-9.]+) Hz,\n"
            r"\t\tflags: ([^\n]*)",
            section,
        )
        chosen = None
        for mode in modes:
            if "current" in mode[3]:
                chosen = mode
                break
        if chosen is None and modes:
            chosen = modes[0]
        if chosen is None and mode_match:
            chosen = (mode_match.group(1), mode_match.group(2), mode_match.group(3), mode_match.group(4))
        if chosen is None:
            width, height, refresh = 1920, 1080, 0.0
        else:
            width, height, refresh = int(chosen[0]), int(chosen[1]), float(chosen[2])
        logical_w = max(1, round(width / scale))
        logical_h = max(1, round(height / scale))
        # wl_output geometry is already in compositor coordinates.
        displays.append(
            Display(
                name=name,
                x=x,
                y=y,
                width=logical_w,
                height=logical_h,
                scale=scale,
                refresh=refresh,
            )
        )
    return _finish(displays)


def parse_kscreen(text: str) -> list[Display]:
    try:
        data = json.loads(text)
    except ValueError:
        return []
    outputs = data.get("outputs")
    if not isinstance(outputs, list):
        return []
    displays: list[Display] = []
    for output in outputs:
        if not isinstance(output, dict):
            continue
        if not output.get("connected", True) or not output.get("enabled", True):
            continue
        name = output.get("name")
        if not name:
            continue
        pos = output.get("pos") or {}
        size = output.get("size") or {}
        width = int(size.get("width") or 0)
        height = int(size.get("height") or 0)
        refresh = 0.0
        modes = output.get("modes") or []
        current_id = output.get("currentModeId")
        for mode in modes:
            if str(mode.get("id")) == str(current_id):
                refresh = float(mode.get("refreshRate") or 0)
                if not width or not height:
                    msize = mode.get("size") or {}
                    width = int(msize.get("width") or 0)
                    height = int(msize.get("height") or 0)
                break
        if not width or not height:
            continue
        displays.append(
            Display(
                name=str(name),
                x=int(pos.get("x") or 0),
                y=int(pos.get("y") or 0),
                width=width,
                height=height,
                scale=float(output.get("scale") or 1.0),
                refresh=refresh,
                primary=int(output.get("priority") or 0) == 0 and not any(
                    int(o.get("priority") or 0) < int(output.get("priority") or 0)
                    for o in outputs
                    if isinstance(o, dict)
                ),
            )
        )
    return _finish(displays)


def parse_niri(text: str) -> list[Display]:
    try:
        data = json.loads(text)
    except ValueError:
        return []
    if isinstance(data, dict) and "outputs" in data:
        data = data["outputs"]
    if not isinstance(data, dict):
        return []
    displays: list[Display] = []
    for name, value in data.items():
        if not isinstance(value, dict):
            continue
        logical = value.get("logical") or value.get("logical_output") or {}
        if not logical and not value.get("width"):
            continue
        width = int(logical.get("width") or value.get("width") or 0)
        height = int(logical.get("height") or value.get("height") or 0)
        if not width or not height:
            continue
        modes = value.get("modes") or []
        refresh = 0.0
        current = value.get("current_mode")
        if isinstance(current, int) and 0 <= current < len(modes):
            mode = modes[current]
            refresh = float(mode.get("refresh_rate") or mode.get("refresh") or 0)
            if refresh > 1000:
                # Niri reports millihartz.
                refresh /= 1000.0
        displays.append(
            Display(
                name=str(value.get("name") or name),
                x=int(logical.get("x") or value.get("x") or 0),
                y=int(logical.get("y") or value.get("y") or 0),
                width=width,
                height=height,
                scale=float(logical.get("scale") or value.get("scale") or 1.0),
                refresh=refresh,
                primary=bool(value.get("primary")),
            )
        )
    return _finish(displays)


def parse_xrandr(text: str) -> list[Display]:
    displays: list[Display] = []
    pattern = re.compile(
        r"^(?P<name>\S+) connected (?P<primary>primary )?(?P<w>\d+)x(?P<h>\d+)\+(?P<x>-?\d+)\+(?P<y>-?\d+)",
        re.MULTILINE,
    )
    for match in pattern.finditer(text):
        displays.append(
            Display(
                name=match.group("name"),
                x=int(match.group("x")),
                y=int(match.group("y")),
                width=int(match.group("w")),
                height=int(match.group("h")),
                primary=bool(match.group("primary")),
            )
        )
    return _finish(displays)


def parse_gnome(serial_state) -> list[Display]:
    """Parse an unpacked org.gnome.Mutter.DisplayConfig.GetCurrentState reply."""
    if not isinstance(serial_state, (tuple, list)) or len(serial_state) < 3:
        return []
    logical_monitors = serial_state[2]
    if not isinstance(logical_monitors, (list, tuple)):
        return []
    displays: list[Display] = []
    for monitor in logical_monitors:
        if not isinstance(monitor, (tuple, list)) or len(monitor) < 6:
            continue
        x, y, scale, transform, primary, monitors = monitor[:6]
        scale = float(scale or 1.0)
        for logical in monitors:
            if not isinstance(logical, (tuple, list)) or len(logical) < 2:
                continue
            connector, mode_id = str(logical[0]), str(logical[1])
            mode_match = re.match(r"(?P<w>\d+)x(?P<h>\d+)@(?P<r>[0-9.]+)", mode_id)
            if mode_match:
                physical_w = int(mode_match.group("w"))
                physical_h = int(mode_match.group("h"))
                refresh = float(mode_match.group("r"))
            else:
                physical_w, physical_h, refresh = 1920, 1080, 0.0
            logical_w = max(1, round(physical_w / scale))
            logical_h = max(1, round(physical_h / scale))
            if int(transform or 0) in {1, 3, 5, 7}:
                logical_w, logical_h = logical_h, logical_w
            displays.append(
                Display(
                    name=connector,
                    x=int(x or 0),
                    y=int(y or 0),
                    width=logical_w,
                    height=logical_h,
                    scale=scale,
                    refresh=refresh,
                    primary=bool(primary),
                )
            )
    return _finish(displays)


def _gnome_displays() -> list[Display]:
    if not os.environ.get("DBUS_SESSION_BUS_ADDRESS") and not os.environ.get("XDG_RUNTIME_DIR"):
        return []
    try:
        import gi

        gi.require_version("Gio", "2.0")
        from gi.repository import Gio, GLib
    except (ImportError, ValueError):
        return []
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        result = bus.call_sync(
            "org.gnome.Mutter.DisplayConfig",
            "/org/gnome/Mutter/DisplayConfig",
            "org.gnome.Mutter.DisplayConfig",
            "GetCurrentState",
            None,
            None,
            Gio.DBusCallFlags.NONE,
            3000,
            None,
        )
        if result is None:
            return []
        return parse_gnome(result.unpack())
    except (GLib.Error, ValueError, TypeError, KeyError, IndexError) as exc:  # bus error or a changed reply format
        LOG.warning("GNOME display query failed, trying other sources: %s", exc)
        return []


def _finish(displays: list[Display]) -> list[Display]:
    seen: set[str] = set()
    unique: list[Display] = []
    for display in displays:
        if display.name in seen:
            continue
        seen.add(display.name)
        unique.append(display)
    unique.sort(key=lambda d: (d.x, d.y, d.name))
    if unique and not any(d.primary for d in unique):
        first = unique[0]
        unique[0] = Display(
            name=first.name,
            x=first.x,
            y=first.y,
            width=first.width,
            height=first.height,
            scale=first.scale,
            refresh=first.refresh,
            primary=True,
            connected=first.connected,
        )
    return unique


def detect() -> list[Display]:
    desktop = _desktop_names()
    session = os.environ.get("XDG_SESSION_TYPE", "").lower()
    wayland = session == "wayland" or bool(os.environ.get("WAYLAND_DISPLAY"))

    if "KDE" in desktop and shutil.which("kscreen-doctor"):
        displays = parse_kscreen(_run(["kscreen-doctor", "-j"], 8))
        if displays:
            return displays

    if "NIRI" in desktop or os.environ.get("NIRI_SOCKET"):
        niri = shutil.which("niri")
        if niri:
            displays = parse_niri(_run([niri, "msg", "--json", "outputs"], 5))
            if displays:
                return displays

    if "GNOME" in desktop:
        displays = _gnome_displays()
        if displays:
            return displays

    if wayland and shutil.which("wayland-info"):
        displays = parse_wayland_info(_run(["wayland-info"], 8))
        if displays:
            return displays

    if shutil.which("kscreen-doctor"):
        displays = parse_kscreen(_run(["kscreen-doctor", "-j"], 8))
        if displays:
            return displays

    if shutil.which("xrandr"):
        displays = parse_xrandr(_run(["xrandr", "--query", "--current"], 5))
        if displays:
            return displays

    return []


def primary(displays: list[Display]) -> Display | None:
    for display in displays:
        if display.primary:
            return display
    return displays[0] if displays else None


def match_display(displays: list[Display], query: str | None) -> Display | None:
    if not displays:
        return None
    if not query or query.lower() in {"primary", "default"}:
        return primary(displays)
    query = query.strip()
    for display in displays:
        if display.name == query:
            return display
    for display in displays:
        if display.name.lower() == query.lower():
            return display
    # Allow a unique prefix (e.g. DP- for DP-1).
    matches = [d for d in displays if d.name.lower().startswith(query.lower())]
    if len(matches) == 1:
        return matches[0]
    return None


def _fills_output(window: dict, size: tuple | None) -> bool:
    """True when the window is laid out at the full logical size of its output."""
    layout = window.get("layout")
    if not isinstance(layout, dict) or not size:
        return False
    try:
        return [int(v) for v in layout.get("window_size")] == [int(size[0]), int(size[1])]
    except (TypeError, ValueError):
        return False


def niri_window_levels(
    workspaces_text: str, windows_text: str, names: list[str], outputs_text: str = ""
) -> dict[str, str]:
    """Per output: "fullscreen", "normal" (an ordinary window is open) or "none".

    Built from ``niri msg --json workspaces``, ``windows`` and ``outputs``.
    Only the workspace shown on each output counts.  A window is fullscreen
    when Niri says so (``is_fullscreen``) or when its size equals the output's
    logical size; a maximised-to-gaps window is an ordinary window.  Our own
    engine windows (titles or app ids containing "wallora" or "wpe") are ignored so the
    wallpaper never pauses itself.
    """
    try:
        workspaces = json.loads(workspaces_text or "[]")
        windows = json.loads(windows_text or "[]")
        outputs = json.loads(outputs_text or "{}")
    except (ValueError, TypeError):
        return {}
    if not isinstance(workspaces, list) or not isinstance(windows, list):
        return {}

    logical: dict[str, tuple | None] = {}
    if isinstance(outputs, dict):
        for name, info in outputs.items():
            size = info.get("logical") if isinstance(info, dict) else None
            if isinstance(size, dict):
                logical[name] = (size.get("width"), size.get("height"))

    active: dict[str, str] = {}
    for ws in workspaces:
        if isinstance(ws, dict) and ws.get("is_active") and ws.get("output") in names:
            active[str(ws.get("id"))] = str(ws["output"])

    levels = {name: "none" for name in names}
    for win in windows:
        if not isinstance(win, dict):
            continue
        output = active.get(str(win.get("workspace_id")))
        if output is None:
            continue
        label = f"{win.get('app_id') or ''} {win.get('title') or ''}".lower()
        if "wpe" in label or "wallora" in label:
            continue
        if win.get("is_fullscreen") or _fills_output(win, logical.get(output)):
            levels[output] = "fullscreen"
        elif levels[output] == "none":
            levels[output] = "normal"
    return levels
