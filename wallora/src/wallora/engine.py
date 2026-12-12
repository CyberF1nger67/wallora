"""Renderer construction: resolve the engine, build the command line, and expose the
process and session helpers the daemon uses.

The session, backend and process parts live in session.py, renderer.py and
errors.py; this module re-exports them so existing ``engine.X`` references keep working.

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
    ``wallora-x11-helper`` turns into a click-through desktop window.  Used on
    GNOME, where Mutter does not implement ``wlr-layer-shell``.

``x11-root``
    Native X11 session: the X11 renderer paints the root pixmap.
"""

from __future__ import annotations

import logging
import os
import shlex
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from . import paths, transcode
from .catalog import Wallpaper
from .config import Config
from .displays import Display
from .errors import EngineError
from .options import OPTIONS, to_bool
from .renderer import (
    EngineProcess,
    descendant_groups,
    kill_stray_renderers,
)
from .session import (
    BACKEND_ALIASES,
    BACKEND_LAYER,
    BACKEND_X11_DESKTOP,
    BACKEND_X11_ROOT,
    BACKENDS,
    LAYERS,
    Session,
    choose_backend,
    detect_session,
    layer_for,
    wayland_protocols,
)
from .steam import SteamState

# Public names of the engine layer.  Everything else lives in the modules above.
__all__ = [
    "BACKENDS", "BACKEND_ALIASES", "BACKEND_LAYER", "BACKEND_X11_DESKTOP", "BACKEND_X11_ROOT",
    "EngineError", "EngineProcess", "EngineSpec", "LAYERS", "ResolvedEngine", "Session",
    "build_spec", "choose_backend", "descendant_groups", "detect_session", "engine_environment",
    "kill_stray_renderers", "layer_for", "resolve_engine", "wayland_protocols",
]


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
            "`./install.sh` from the project folder (or `wallora/scripts/build-engine.sh`)."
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


LOG = logging.getLogger("wallora.engine")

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


_RENDER_SCALE = OPTIONS["render_scale"]


def _render_scale(value) -> float:
    """Render scale from the saved setting.

    Bounds come from the options.py registry, not duplicated here. A value outside
    the bounds or a non-numeric one is replaced with 1.0 with a warning in the log.
    """
    try:
        scale = float(value or 1.0)
    except (TypeError, ValueError):
        scale = 1.0
    if not _RENDER_SCALE.lo <= scale <= _RENDER_SCALE.hi:
        LOG.warning("render_scale %r is outside [%s, %s]; using 1.0",
                    value, _RENDER_SCALE.lo, _RENDER_SCALE.hi)
        return 1.0
    return round(scale, 3)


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


def int_setting(value, default: int, name: str, lo: int, hi: int) -> int:
    """A whole-number setting, clamped to [lo, hi]. Empty means the default.

    A value that is not a number (a hand-edited config) raises EngineError, so the
    settings screen rejects it and the saved config is rolled back.
    """
    if not value:
        value = default
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise EngineError(f"{name} must be a whole number, got {value!r}") from None
    return max(lo, min(hi, number))


def _append_flag(command: list[str], flag: str) -> None:
    if flag not in command:
        command.append(flag)


def _color_adjustments(binary: Path, settings: dict) -> tuple[list[str], list[str]]:
    """Color flags for the renderer, and warnings for the ones it cannot take.

    Neutral values ("default" scheme, 0 for the sliders) add nothing, so the default
    command line stays the same.  Values use the ``--flag=value`` form, because a
    negative number after a separate flag can be read as an option.
    """
    flags: list[str] = []
    warnings: list[str] = []
    requested: list[tuple[str, str]] = []
    scheme = str(settings.get("color_scheme") or "default")
    if scheme != "default":
        requested.append(("--color-scheme", scheme))
    for name, flag in (("color_temperature", "--color-temperature"), ("brightness", "--brightness"),
                       ("contrast", "--contrast"), ("saturation", "--saturation")):
        value = _color_int(settings.get(name), OPTIONS[name].lo, OPTIONS[name].hi)
        if value != 0:
            requested.append((flag, str(value)))
    for flag, value in requested:
        if _engine_supports(binary, flag):
            flags.append(f"{flag}={value}")
        else:
            warnings.append(f"engine has no {flag} (old build); color setting ignored. Rebuild the engine.")
    return flags, warnings


def _color_int(value, lo: float, hi: float) -> int:
    """A color slider value clamped to its range. 0 is a real value here, not a missing one."""
    if value is None or value == "":
        return 0
    try:
        number = int(value)
    except (TypeError, ValueError):
        return 0
    return max(int(lo), min(int(hi), number))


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

    fps = int_setting(settings.get("fps"), 30, "fps", 1, 480)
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
    render_scale = _render_scale(settings.get("render_scale"))
    # Only pass the flag when it changes something, so default setups keep the exact old command line.
    if render_scale != 1.0:
        if _engine_supports(resolved.binary, "--render-scale"):
            command.extend(["--render-scale", f"{render_scale:g}"])
        else:
            LOG.warning("engine has no --render-scale (old build); render scale ignored. Rebuild the engine.")

    color_flags, color_warnings = _color_adjustments(resolved.binary, settings)
    command.extend(color_flags)
    for message in color_warnings:
        LOG.warning(message)

    if to_bool(settings.get("muted"), False):
        _append_flag(command, "--silent")
    else:
        command.extend(["--volume", str(int_setting(settings.get("volume"), 0, "volume", 0, 100))])
    if not to_bool(settings.get("automute"), True):
        _append_flag(command, "--noautomute")
    if not to_bool(settings.get("audio_reactive"), True):
        _append_flag(command, "--no-audio-processing")
    if not to_bool(settings.get("interactive"), True):
        _append_flag(command, "--disable-mouse")
    if not to_bool(settings.get("parallax"), True):
        _append_flag(command, "--disable-parallax")
    if not to_bool(settings.get("particles"), True):
        _append_flag(command, "--disable-particles")

    pause = to_bool(settings.get("pause_on_fullscreen"), True)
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
        elif pause and to_bool(settings.get("fullscreen_pause_only_active"), True):
            _append_flag(command, "--fullscreen-pause-only-active")
        if not pause:
            _append_flag(command, "--no-fullscreen-pause")
    else:
        if not pause:
            _append_flag(command, "--no-fullscreen-pause")

    # User property overrides stored by `wallora property`.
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
                "The X11 desktop helper is not built. Run ./install.sh "
                "(it compiles native/wallora-x11-helper.c)."
            )
        helper_command = [
            str(helper),
            "--pid",
            "{pid}",
            "--geometry",
            f"{display.x},{display.y},{display.width},{display.height}",
            "--title",
            f"wallora {display.name}",
        ]
        # A desktop wallpaper must never steal clicks from icons or windows.
        helper_command.append("--input-none")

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
        nice=10 if to_bool(settings.get("low_priority"), False) else 0,
    )


