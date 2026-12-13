"""Desktop session detection and renderer backend choice.

Looks at the environment, the logind session and the Wayland compositor to decide
which renderer backend to use and which layer the wallpaper sits on.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from .errors import EngineError


BACKEND_LAYER = "layer-shell"
BACKEND_X11_DESKTOP = "x11-desktop"
BACKEND_X11_ROOT = "x11-root"
BACKENDS = {BACKEND_LAYER, BACKEND_X11_DESKTOP, BACKEND_X11_ROOT, "auto"}

# Aliases accepted from older configuration files.
BACKEND_ALIASES = {
    "gnome-xwayland": BACKEND_X11_DESKTOP,
    "x11": BACKEND_X11_ROOT,
    "wayland": BACKEND_LAYER,
    "layershell": BACKEND_LAYER,
}

LAYERS = {"auto", "background", "bottom", "top", "overlay"}


@dataclass(frozen=True)
class Session:
    session_type: str
    desktop: str
    wayland: bool
    x11: bool
    display: str | None

    @property
    def is_gnome(self) -> bool:
        return "GNOME" in self.desktop.upper() or "UNITY" in self.desktop.upper()

    @property
    def is_kde(self) -> bool:
        return "KDE" in self.desktop.upper() or "PLASMA" in self.desktop.upper()

    @property
    def is_cinnamon(self) -> bool:
        return "CINNAMON" in self.desktop.upper()

    @property
    def is_niri(self) -> bool:
        return "NIRI" in self.desktop.upper() or bool(os.environ.get("NIRI_SOCKET"))


def _discover_niri_socket() -> str | None:
    """Find Niri's IPC socket when NIRI_SOCKET was not inherited.

    Niri names it ``$XDG_RUNTIME_DIR/niri.<WAYLAND_DISPLAY>.<pid>.sock``.  A
    systemd user service does not get NIRI_SOCKET unless Niri exported it, so
    without this the daemon sees no window state at all and cannot pause.
    """
    if os.environ.get("NIRI_SOCKET"):
        return os.environ["NIRI_SOCKET"]
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    if not runtime:
        return None
    wayland = os.environ.get("WAYLAND_DISPLAY")
    patterns = [f"niri.{wayland}.*.sock"] if wayland else []
    patterns.append("niri.*.sock")
    for pattern in patterns:
        try:
            found = [p for p in Path(runtime).glob(pattern) if p.is_socket()]
        except OSError:
            continue
        if found:
            newest = max(found, key=lambda p: p.stat().st_mtime)
            os.environ["NIRI_SOCKET"] = str(newest)
            return str(newest)
    return None


def _socket_session_info() -> tuple[str | None, str | None]:
    """Recover WAYLAND_DISPLAY/DISPLAY and logind's desktop name.

    systemd user services and `wallora daemon` started from a TTY do not
    inherit the graphical session variables.  The sockets are a reliable
    fallback, and logind knows which desktop owns the session.
    """
    wayland_display = os.environ.get("WAYLAND_DISPLAY")
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    if not wayland_display and runtime:
        try:
            for candidate in sorted(Path(runtime).glob("wayland-*")):
                if candidate.is_socket():
                    wayland_display = candidate.name
                    os.environ["WAYLAND_DISPLAY"] = wayland_display
                    break
        except OSError:
            pass
    if not os.environ.get("DISPLAY"):
        try:
            for candidate in sorted(Path("/tmp/.X11-unix").glob("X*")):
                name = candidate.name[1:]
                if name.isdigit():
                    os.environ["DISPLAY"] = ":" + name
                    break
        except OSError:
            pass

    _discover_niri_socket()

    desktop = os.environ.get("XDG_CURRENT_DESKTOP") or os.environ.get("DESKTOP_SESSION")
    if not desktop and os.environ.get("KDE_FULL_SESSION"):
        desktop = "KDE"
    if not desktop and os.environ.get("GNOME_DESKTOP_SESSION_ID"):
        desktop = "GNOME"
    if not desktop and os.environ.get("NIRI_SOCKET"):
        desktop = "niri"
    session_type = os.environ.get("XDG_SESSION_TYPE")
    if (not desktop or not session_type) and shutil.which("loginctl"):
        session_id = os.environ.get("XDG_SESSION_ID")
        command = ["loginctl", "show-session"]
        if session_id:
            command.append(session_id)
        command.extend(["-p", "Desktop", "-p", "Type", "--value"])
        try:
            output = subprocess.run(
                command, capture_output=True, text=True, timeout=3, check=False
            ).stdout.splitlines()
        except (OSError, subprocess.TimeoutExpired):
            output = []
        values = [line.strip() for line in output if line.strip()]
        if not desktop and values:
            desktop = values[0]
        if not session_type and len(values) > 1:
            candidate = values[1].lower()
            if candidate in {"wayland", "x11", "tty"}:
                session_type = candidate
    return wayland_display, desktop


def detect_session() -> Session:
    wayland_display, desktop = _socket_session_info()
    session_type = (os.environ.get("XDG_SESSION_TYPE", "") or "").lower()
    wayland_display = wayland_display or os.environ.get("WAYLAND_DISPLAY")
    wayland = session_type == "wayland" or bool(wayland_display)
    x11 = bool(os.environ.get("DISPLAY"))
    if not session_type:
        session_type = "wayland" if wayland else ("x11" if x11 else "")
    return Session(
        session_type=session_type,
        desktop=desktop or "",
        wayland=wayland,
        x11=x11,
        display=os.environ.get("DISPLAY"),
    )


_PROTOCOL_CACHE: set[str] | None = None


def wayland_protocols() -> set[str]:
    """Return the compositor's advertised globals, cached per process."""
    global _PROTOCOL_CACHE
    if _PROTOCOL_CACHE is not None:
        return _PROTOCOL_CACHE
    import shutil

    result: set[str] = set()
    if shutil.which("wayland-info"):
        try:
            output = subprocess.run(
                ["wayland-info"], capture_output=True, text=True, timeout=8, check=False
            ).stdout
            for line in output.splitlines():
                if line.startswith("interface: ") and "'" in line:
                    result.add(line.split("'")[1])
        except (OSError, subprocess.TimeoutExpired):
            pass
    _PROTOCOL_CACHE = result
    return result


def choose_backend(session: Session | None = None, requested: str = "auto") -> str:
    session = session or detect_session()
    if requested:
        requested = BACKEND_ALIASES.get(requested, requested)
    if requested and requested != "auto":
        if requested not in BACKENDS - {"auto"}:
            raise EngineError(
                f"Unknown backend {requested!r}. Choose auto, {BACKEND_LAYER}, "
                f"{BACKEND_X11_DESKTOP} or {BACKEND_X11_ROOT}."
            )
        return requested
    if not session.wayland:
        return BACKEND_X11_ROOT
    protocols = wayland_protocols()
    layer = "zwlr_layer_shell_v1" in protocols
    if session.is_cinnamon:
        # Muffin, Cinnamon's compositor on Wayland, does not expose
        # wlr-layer-shell either, so the wallpaper uses the same XWayland
        # desktop window as on GNOME.  Without this check a missing
        # wayland-info would pick layer-shell, which Cinnamon cannot show.
        if session.x11:
            return BACKEND_X11_DESKTOP
        raise EngineError(
            "Cinnamon on Wayland was detected but XWayland is unavailable. "
            "Enable XWayland (it is on by default in Cinnamon)."
        )
    if session.is_gnome:
        # Mutter does not expose wlr-layer-shell.  Even if a future version
        # does, an XWayland desktop window keeps GNOME's own desktop icons on
        # top because Mutter manages DESKTOP windows in the desktop layer.
        if session.x11:
            return BACKEND_X11_DESKTOP
        raise EngineError(
            "GNOME on Wayland was detected but XWayland is unavailable. "
            "Enable XWayland or install the GNOME extension."
        )
    if layer:
        return BACKEND_LAYER
    if not protocols:
        # wayland-info is not installed, so no globals could be inspected.
        # EVERY supported non-GNOME Wayland compositor (KWin, Niri, sway,
        # Hyprland, ...) implements wlr-layer-shell; the X11 desktop-window
        # fallback is known not to be visible on KWin.  Try layer-shell and
        # let `wallora doctor` explain how to install wayland-utils.
        return BACKEND_LAYER
    if session.x11:
        return BACKEND_X11_DESKTOP
    raise EngineError(
        "This Wayland compositor supports neither wlr-layer-shell nor XWayland. "
        "Only KWin, Niri, wlroots compositors and GNOME (with XWayland) are supported."
    )


def layer_for(session: Session, settings: dict) -> str:
    requested = str(settings.get("layer") or "auto").lower()
    if requested in LAYERS - {"auto"}:
        return requested
    # Niri hides layer-shell surfaces unless they are placed within the
    # backdrop when the background layer is used.  Its recommended setup is
    # therefore the background layer plus a layer-rule.
    if session.is_niri:
        return "background"
    # KWin paints its own wallpaper above the background layer; bottom is the
    # lowest layer that is actually visible there.  That also hides Plasma's
    # desktop icons, so with kde_icons the renderer goes below plasmashell
    # and Plasma's own wallpaper is made transparent (see kde_icons.py).
    if session.is_kde and settings.get("kde_icons"):
        return "background"
    return "bottom"


