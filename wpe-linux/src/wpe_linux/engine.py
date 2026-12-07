"""Renderer process construction and lifecycle.

The actual pixel rendering is performed by linux-wallpaperengine, which is the
only mature OpenGL/CEF implementation that reads Wallpaper Engine's original
scene, video and web formats.  This module does not reimplement rendering; it
feeds that renderer the original Steam/Workshop files and integrates its
surfaces with the desktop.

Backends
--------
``layer-shell``
    Native Wayland: one ``wlr-layer-shell`` surface per output.  Used on KWin,
    Niri and other wlroots-style compositors.  KWin draws its own wallpaper
    below the ``background`` layer, so the visible layer there is ``bottom``.

``x11-desktop``
    XWayland: the renderer creates an ordinary window which
    ``wpe-x11-helper`` turns into a click-through desktop window.  Used on
    GNOME, where Mutter does not implement ``wlr-layer-shell``.

``x11-root``
    Native X11 session: the X11 renderer paints the root pixmap.
"""

from __future__ import annotations

import logging
import os
import shlex
import shutil
import signal
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path

from . import paths, transcode
from .catalog import Wallpaper
from .config import Config
from .displays import Display
from .steam import SteamState


class EngineError(RuntimeError):
    pass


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

    systemd user services and `wpe-linux daemon` started from a TTY do not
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
        # let `wpe-linux doctor` explain how to install wayland-utils.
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


@dataclass
class ResolvedEngine:
    binary: Path
    assets: Path
    steam: SteamState
    warnings: list[str] = field(default_factory=list)


def resolve_engine(config: Config, steam_state: SteamState | None = None) -> ResolvedEngine:
    steam_state = steam_state or SteamState()
    explicit_binary = config.engine.get("binary")
    binary = paths.find_engine_binary(explicit_binary)
    warnings: list[str] = []
    if binary is None:
        raise EngineError(
            "The linux-wallpaperengine renderer is not installed. Run "
            "`./scripts/install.sh` (or `./scripts/build-engine.sh`)."
        )
    assets_value = config.engine.get("assets_dir")
    if assets_value:
        assets = Path(str(assets_value)).expanduser()
    elif steam_state.engine:
        assets = steam_state.engine.assets
    else:
        candidates = [
            binary.parent / "assets",
            binary.parent.parent / "assets",
            binary.parent.parent.parent / "assets",
        ]
        assets = next((c for c in candidates if (c / "shaders").is_dir()), binary.parent / "assets")
    if not (assets / "shaders").is_dir():
        warnings.append(
            f"Wallpaper Engine assets were not found at {assets}. Scene wallpapers will fail; "
            "set engine.assets_dir or install Wallpaper Engine from Steam."
        )
    return ResolvedEngine(
        binary=binary, assets=assets, steam=steam_state, warnings=warnings
    )


LOG = logging.getLogger("wpe-linux.engine")

_SUPPORT_CACHE: dict[tuple[str, str], bool] = {}


def _engine_supports(binary: Path, option: str) -> bool:
    """True if the installed renderer advertises *option* in its --help. Cached per binary.

    An old renderer exits at once on an unknown option, which makes every wallpaper vanish.
    Checking first lets the wrapper skip the option and keep the wallpaper running.
    """
    key = (str(binary), option)
    if key not in _SUPPORT_CACHE:
        try:
            result = subprocess.run(
                [str(binary), "--help"], capture_output=True, text=True, timeout=20,
                env=engine_environment(binary),
            )
            _SUPPORT_CACHE[key] = option in (result.stdout + result.stderr)
        except (OSError, subprocess.SubprocessError):
            _SUPPORT_CACHE[key] = False
    return _SUPPORT_CACHE[key]


def engine_environment(binary: Path) -> dict[str, str]:
    """Libraries shipped next to the engine (CEF, kissfft) must be found."""
    env = os.environ.copy()
    library_paths = [str(binary.parent)]
    for extra in (binary.parent.parent / "lib", binary.parent.parent / "build" / "lib"):
        if extra.is_dir():
            library_paths.append(str(extra))
    current = env.get("LD_LIBRARY_PATH")
    if current:
        library_paths.append(current)
    env["LD_LIBRARY_PATH"] = ":".join(library_paths)
    # CEF extracts and runs helper binaries from its own directory.
    env.setdefault("CEF_PATH", str(binary.parent))
    return env


@dataclass
class EngineSpec:
    display: Display
    wallpaper: Wallpaper
    settings: dict
    backend: str
    command: list[str]
    env: dict[str, str]
    log_path: Path
    helper_command: list[str] | None = None
    warnings: list[str] = field(default_factory=list)
    nice: int = 0

    @property
    def fingerprint(self) -> tuple:
        return (
            tuple(self.command),
            tuple(sorted(self.env.items())),
            tuple(self.helper_command or ()),
            self.nice,
        )

    def preview(self) -> str:
        return " ".join(shlex.quote(part) for part in self.command)


def _append_flag(command: list[str], flag: str) -> None:
    if flag not in command:
        command.append(flag)


def _bool(value, default: bool = True) -> bool:
    if value is None:
        return default
    return bool(value)


def build_spec(
    wallpaper: Wallpaper,
    display: Display,
    settings: dict,
    config: Config,
    steam_state: SteamState,
) -> EngineSpec:
    session = detect_session()
    backend = choose_backend(session, str(settings.get("backend") or "auto"))
    resolved = resolve_engine(config, steam_state)

    if not wallpaper.supported:
        raise EngineError(
            f"Wallpaper type {wallpaper.type!r} cannot be rendered on Linux by the native engine. "
            "Supported types: scene, video, web."
        )
    if not wallpaper.path.is_dir():
        raise EngineError(f"Wallpaper directory disappeared: {wallpaper.path}")
    if not (resolved.assets / "shaders").is_dir():
        raise EngineError(
            f"Wallpaper Engine assets are unavailable ({resolved.assets}). "
            "Install Wallpaper Engine from Steam or set engine.assets_dir."
        )

    command: list[str] = [str(resolved.binary), "--assets-dir", str(resolved.assets)]
    warnings = list(resolved.warnings)

    fps = max(1, min(480, int(settings.get("fps") or 30)))
    command.extend(["--fps", str(fps)])
    command.extend(["--scaling", str(settings.get("scaling") or "fill")])
    command.extend(["--clamp", str(settings.get("clamping") or "clamp")])
    hwdec = str(settings.get("hwdec") or "auto")
    if hwdec not in {"auto", "no", "nvdec-copy"}:
        hwdec = "auto"
    command.extend(["--hwdec", hwdec])
    # Texture options are passed only when they change something, so the default command line stays the same.
    texture_quality = str(settings.get("texture_quality") or "full")
    if texture_quality in {"half", "quarter"}:
        if _engine_supports(resolved.binary, "--texture-quality"):
            command.extend(["--texture-quality", texture_quality])
        else:
            LOG.warning("engine has no --texture-quality (old build); texture quality ignored. Rebuild the engine.")
    texture_filter = str(settings.get("texture_filter") or "default")
    if texture_filter in {"linear", "nearest"}:
        if _engine_supports(resolved.binary, "--texture-filter"):
            command.extend(["--texture-filter", texture_filter])
        else:
            LOG.warning("engine has no --texture-filter (old build); texture filter ignored. Rebuild the engine.")
    try:
        render_scale = float(settings.get("render_scale") or 1.0)
    except (TypeError, ValueError):
        render_scale = 1.0
    if not 0.25 <= render_scale <= 1.0:
        render_scale = 1.0
    # Only pass the flag when it changes something, so default setups keep the exact old command line.
    if render_scale != 1.0:
        command.extend(["--render-scale", f"{render_scale:g}"])

    if _bool(settings.get("muted"), False):
        _append_flag(command, "--silent")
    else:
        command.extend(["--volume", str(max(0, min(100, int(settings.get("volume") or 0))))])
    if not _bool(settings.get("automute"), True):
        _append_flag(command, "--noautomute")
    if not _bool(settings.get("audio_reactive"), True):
        _append_flag(command, "--no-audio-processing")
    if not _bool(settings.get("interactive"), True):
        _append_flag(command, "--disable-mouse")
    if not _bool(settings.get("parallax"), True):
        _append_flag(command, "--disable-parallax")
    if not _bool(settings.get("particles"), True):
        _append_flag(command, "--disable-particles")

    pause = _bool(settings.get("pause_on_fullscreen"), True)
    if backend in {BACKEND_LAYER, BACKEND_X11_DESKTOP} and session.wayland:
        protocols = wayland_protocols()
        if pause and "zwlr_foreign_toplevel_management_v1" not in protocols:
            # KWin does not expose foreign-toplevel management.  Passing the
            # flag prevents the renderer from aborting while binding it.
            _append_flag(command, "--no-fullscreen-pause")
            warnings.append(
                "This compositor does not expose wlr-foreign-toplevel-management; "
                "automatic fullscreen pause is disabled."
            )
        elif pause and _bool(settings.get("fullscreen_pause_only_active"), True):
            _append_flag(command, "--fullscreen-pause-only-active")
        if not pause:
            _append_flag(command, "--no-fullscreen-pause")
    else:
        if not pause:
            _append_flag(command, "--no-fullscreen-pause")

    # User property overrides stored by `wpe-linux property`.
    overrides = settings.get("properties")
    if isinstance(overrides, dict):
        for key, value in overrides.items():
            if value is None:
                continue
            if isinstance(value, bool):
                value = "1" if value else "0"
            command.extend(["--set-property", f"{key}={value}"])

    if backend == BACKEND_LAYER:
        command.extend(["--screen-root", display.name, "--layer", layer_for(session, settings)])
    elif backend == BACKEND_X11_DESKTOP:
        if not session.x11:
            raise EngineError(
                "The XWayland backend requires DISPLAY to be set. "
                "Enable XWayland or use the layer-shell backend."
            )
        command.extend(["--window", f"{display.x}x{display.y}x{display.width}x{display.height}"])
    elif backend == BACKEND_X11_ROOT:
        if not session.x11 or session.wayland:
            raise EngineError(
                "The x11-root backend only works in a native X11 session. "
                "On Wayland use layer-shell or x11-desktop."
            )
        command.extend(["--screen-root", display.name])
    else:
        raise EngineError(f"Unknown backend {backend!r}")

    bg_path = wallpaper.path
    if settings.get("transcode_video", True):
        # Video taller than the monitor is re-encoded once for that monitor (cached).
        bg_path = transcode.prepared_path(wallpaper, display.height)
    command.extend(["--bg", str(bg_path)])

    for extra in settings.get("extra_args") or []:
        if isinstance(extra, str) and extra:
            command.append(extra)

    env = engine_environment(resolved.binary)
    if backend == BACKEND_X11_DESKTOP:
        env["XDG_SESSION_TYPE"] = "x11"
        env.pop("WAYLAND_DISPLAY", None)
        if session.display:
            env["DISPLAY"] = session.display
    else:
        env["XDG_SESSION_TYPE"] = "wayland" if session.wayland else "x11"
        if session.wayland and os.environ.get("WAYLAND_DISPLAY"):
            env["WAYLAND_DISPLAY"] = os.environ["WAYLAND_DISPLAY"]
    for key, value in (settings.get("env") or {}).items():
        env[str(key)] = str(value)

    helper_command = None
    if backend == BACKEND_X11_DESKTOP:
        helper = paths.find_x11_helper()
        if helper is None:
            raise EngineError(
                "The X11 desktop helper is not built. Run ./scripts/install.sh "
                "(it compiles native/wpe-x11-helper.c)."
            )
        helper_command = [
            str(helper),
            "--pid",
            "{pid}",
            "--geometry",
            f"{display.x},{display.y},{display.width},{display.height}",
            "--title",
            f"wpe-linux {display.name}",
        ]
        # A desktop wallpaper must never steal clicks from icons or windows.
        helper_command.append("--input-none")
        if not _bool(settings.get("interactive"), True):
            # Nothing to do beyond click-through, but keep the flag explicit.
            pass

    safe_name = "".join(ch if ch.isalnum() or ch in "-_." else "_" for ch in display.name)
    log_path = paths.log_dir() / f"engine-{safe_name}.log"
    return EngineSpec(
        display=display,
        wallpaper=wallpaper,
        settings=settings,
        backend=backend,
        command=command,
        env=env,
        log_path=log_path,
        helper_command=helper_command,
        warnings=warnings,
        nice=10 if _bool(settings.get("low_priority"), False) else 0,
    )


def _group_exists(pgid: int) -> bool:
    """True while any process (including zombies not yet reaped) is in group *pgid*."""
    try:
        os.killpg(pgid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def _signal_group(pgid: int, sig: int) -> None:
    try:
        os.killpg(pgid, sig)
    except OSError:
        pass


def _wait_group_gone(pgid: int, proc: subprocess.Popen | None, timeout: float) -> None:
    deadline = time.monotonic() + timeout
    while True:
        if proc is not None:
            # Reap the leader as soon as it exits so it does not linger as a zombie.
            proc.poll()
        if not _group_exists(pgid) or time.monotonic() >= deadline:
            return
        time.sleep(0.05)


def _terminate_group(pgid: int, proc: subprocess.Popen | None, timeout: float) -> None:
    """Stop every process in group *pgid*: SIGTERM first, SIGKILL if they ignore it."""
    # A SIGSTOPped process cannot handle SIGTERM until it is resumed.
    _signal_group(pgid, signal.SIGCONT)
    _signal_group(pgid, signal.SIGTERM)
    _wait_group_gone(pgid, proc, timeout)
    if _group_exists(pgid):
        _signal_group(pgid, signal.SIGKILL)
        _wait_group_gone(pgid, proc, 3.0)


def _renderer_groups(binary: Path) -> set[int]:
    """Process groups of every running process executing the renderer *binary*.

    Only the exact binary counts. Matching a whole directory is unsafe: the
    binary is often found in shared folders such as ~/.local/bin or /usr/local/bin.
    """
    target = str(binary.resolve())
    groups: set[int] = set()
    try:
        entries = os.listdir("/proc")
    except OSError:
        return groups
    for entry in entries:
        if not entry.isdigit():
            continue
        try:
            if os.readlink(f"/proc/{entry}/exe") == target:
                groups.add(os.getpgid(int(entry)))
        except OSError:
            continue
    return groups


def descendant_groups(roots: set[int]) -> set[int]:
    """Process groups of every descendant of the processes in *roots*.

    A renderer starts helper processes of its own binary, sometimes in a new
    session (setsid). They belong to the renderer, so they must not be treated
    as strays.
    """
    children: dict[int, list[tuple[int, int]]] = {}
    try:
        entries = os.listdir("/proc")
    except OSError:
        return set()
    for entry in entries:
        if not entry.isdigit():
            continue
        try:
            with open(f"/proc/{entry}/stat", encoding="utf-8") as handle:
                fields = handle.read().rsplit(")", 1)[1].split()
            ppid, pgrp = int(fields[1]), int(fields[2])
        except (OSError, IndexError, ValueError):
            continue
        children.setdefault(ppid, []).append((int(entry), pgrp))
    groups: set[int] = set()
    seen = set(roots)
    stack = list(roots)
    while stack:
        pid = stack.pop()
        for child, pgrp in children.get(pid, []):
            groups.add(pgrp)
            if child not in seen:
                seen.add(child)
                stack.append(child)
    return groups


def kill_stray_renderers(binary: Path, keep: set[int]) -> list[int]:
    """Kill every renderer group running *binary* that is not in *keep*.

    Catches renderers left behind by an earlier daemon, by a crash whose child
    processes survived, or by any path that dropped a process without stopping it.
    """
    own = os.getpgrp()
    victims = sorted(g for g in _renderer_groups(binary) if g not in keep and g != own)
    for pgid in victims:
        _terminate_group(pgid, None, 2.0)
    return victims


class EngineProcess:
    def __init__(self, spec: EngineSpec) -> None:
        self.spec = spec
        self.process: subprocess.Popen | None = None
        self.state = "stopped"
        self.started_at = 0.0
        self.last_exit: int | None = None
        self.last_error: str | None = None
        self.restarts = 0
        self._log_handle = None
        self._helper: subprocess.Popen | None = None
        # Process group of the renderer (start_new_session makes the leader its id).
        # Kept separately from self.process because poll() may reap the leader
        # while its children are still running.
        self.pgid: int | None = None
        # Monotonic time after which a freshly started renderer is paused, so it
        # can draw its first frame before SIGSTOP freezes it (see Daemon.tick).
        self.pause_after: float | None = None

    @property
    def pid(self) -> int | None:
        return self.process.pid if self.process and self.process.poll() is None else None

    @property
    def alive(self) -> bool:
        return self.process is not None and self.process.poll() is None

    def start(self) -> None:
        self.stop()
        self.spec.log_path.parent.mkdir(parents=True, exist_ok=True)
        self._log_handle = open(self.spec.log_path, "ab", buffering=0)
        self._log_handle.write(
            f"\n===== {time.strftime('%Y-%m-%d %H:%M:%S')} starting =====\n".encode()
        )
        self._log_handle.write((self.spec.preview() + "\n").encode())
        self._log_handle.flush()
        try:
            self.process = subprocess.Popen(
                self.spec.command,
                env=self.spec.env,
                stdin=subprocess.DEVNULL,
                stdout=self._log_handle,
                stderr=subprocess.STDOUT,
                start_new_session=True,
                close_fds=True,
            )
        except OSError as exc:
            self.state = "failed"
            self.last_error = f"Failed to launch renderer: {exc}"
            if self._log_handle:
                self._log_handle.write((self.last_error + "\n").encode())
                self._log_handle.close()
                self._log_handle = None
            raise EngineError(self.last_error) from exc
        if getattr(self.spec, "nice", 0):
            try:
                os.setpriority(os.PRIO_PROCESS, self.process.pid, int(self.spec.nice))
            except OSError:
                pass
        self.state = "running"
        self.started_at = time.time()
        self.last_exit = None
        self.last_error = None
        self.pause_after = None
        self.pgid = self.process.pid
        if self.spec.helper_command:
            helper = list(self.spec.helper_command)
            helper[helper.index("{pid}")] = str(self.process.pid)
            helper_log = self.spec.log_path.with_suffix(".helper.log")
            try:
                with open(helper_log, "ab", buffering=0) as handle:
                    self._helper = subprocess.Popen(
                        helper,
                        env=self.spec.env,
                        stdin=subprocess.DEVNULL,
                        stdout=handle,
                        stderr=subprocess.STDOUT,
                        start_new_session=True,
                    )
            except OSError as exc:
                self.last_error = f"X11 desktop helper failed: {exc}"

    @property
    def owned_groups(self) -> set[int]:
        """Process groups this object is responsible for (renderer and its helper)."""
        groups: set[int] = set()
        if self.pgid is not None:
            groups.add(self.pgid)
        if self._helper is not None:
            groups.add(self._helper.pid)
        return groups

    def stop(self, timeout: float = 3.0) -> None:
        """Stop the renderer and everything it started, even if the leader already exited."""
        if self._helper is not None:
            _terminate_group(self._helper.pid, self._helper, 1.0)
        self._helper = None
        if self.pgid is not None:
            _terminate_group(self.pgid, self.process, timeout)
        if self.process:
            self.last_exit = self.process.poll()
        self.process = None
        self.pgid = None
        self.state = "stopped"
        if self._log_handle:
            try:
                self._log_handle.write(
                    f"===== {time.strftime('%Y-%m-%d %H:%M:%S')} stopped =====\n".encode()
                )
                self._log_handle.close()
            except OSError:
                pass
            self._log_handle = None

    def pause(self) -> None:
        # Freeze the whole group: web wallpapers run in child processes too.
        if self.pgid is not None and _group_exists(self.pgid):
            _signal_group(self.pgid, signal.SIGSTOP)
            self.state = "paused"

    def resume(self) -> None:
        if self.pgid is not None and _group_exists(self.pgid):
            _signal_group(self.pgid, signal.SIGCONT)
            self.state = "running"

    def poll(self) -> int | None:
        if self.process is None:
            return self.last_exit
        code = self.process.poll()
        if code is not None:
            self.last_exit = code
            self.process = None
            if self.state != "stopped":
                self.state = "exited" if code == 0 else "failed"
            if code != 0:
                tail = self.tail_log(12)
                self.last_error = f"Renderer exited with code {code}" + (f":\n{tail}" if tail else "")
        return code

    def tail_log(self, lines: int = 30) -> str:
        try:
            with open(self.spec.log_path, "r", encoding="utf-8", errors="replace") as handle:
                content = handle.readlines()
            return "".join(content[-lines:]).strip()
        except OSError:
            return ""

    def status(self) -> dict:
        return {
            "display": self.spec.display.name,
            "state": self.state,
            "pid": self.pid,
            "backend": self.spec.backend,
            "wallpaper": self.spec.wallpaper.to_dict(),
            "fps": self.spec.settings.get("fps"),
            "muted": self.spec.settings.get("muted"),
            "started_at": self.started_at,
            "uptime": round(time.time() - self.started_at, 1) if self.started_at else 0,
            "restarts": self.restarts,
            "last_exit": self.last_exit,
            "last_error": self.last_error,
            "warnings": self.spec.warnings,
            "command": self.spec.command,
            "log": str(self.spec.log_path),
        }
