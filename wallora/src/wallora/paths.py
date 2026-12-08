"""XDG paths and runtime locations used by wallora."""

from __future__ import annotations

import os
import shutil
from pathlib import Path


def _xdg(env: str, default: str) -> Path:
    value = os.environ.get(env)
    if value:
        return Path(value).expanduser()
    return Path.home() / default


CONFIG_DIR = _xdg("XDG_CONFIG_HOME", ".config") / "wallora"
STATE_DIR = _xdg("XDG_STATE_HOME", ".local/state") / "wallora"
CACHE_DIR = _xdg("XDG_CACHE_HOME", ".cache") / "wallora"
DATA_DIR = _xdg("XDG_DATA_HOME", ".local/share") / "wallora"
OPT_DIR = Path.home() / ".local/opt/wallora"


def runtime_dir() -> Path:
    base = os.environ.get("XDG_RUNTIME_DIR")
    if base:
        return Path(base) / "wallora"
    return STATE_DIR / "run"


def config_file() -> Path:
    return Path(os.environ.get("WPE_CONFIG", CONFIG_DIR / "config.json")).expanduser()


def socket_file() -> Path:
    return Path(os.environ.get("WPE_SOCKET", runtime_dir() / "control.sock")).expanduser()


def pid_file() -> Path:
    return Path(os.environ.get("WPE_PIDFILE", runtime_dir() / "daemon.pid")).expanduser()


def log_dir() -> Path:
    return Path(os.environ.get("WPE_LOG_DIR", STATE_DIR / "logs")).expanduser()


def ensure_runtime_dirs() -> None:
    for directory in (CONFIG_DIR, STATE_DIR, CACHE_DIR, DATA_DIR, runtime_dir(), log_dir()):
        directory.mkdir(parents=True, exist_ok=True)
    try:
        runtime_dir().chmod(0o700)
    except OSError:
        pass


def _project_root() -> Path | None:
    # src/wallora/paths.py -> project root
    candidate = Path(__file__).resolve().parents[2]
    if (candidate / "pyproject.toml").exists() or (candidate / "scripts").is_dir():
        return candidate
    return None


def engine_candidates() -> list[Path]:
    env = os.environ.get("WPE_ENGINE_BIN")
    result: list[Path] = []
    if env:
        result.append(Path(env).expanduser())
    result.extend(
        [
            OPT_DIR / "engine" / "linux-wallpaperengine",
            OPT_DIR / "engine" / "output" / "linux-wallpaperengine",
            Path.home() / ".local/bin/linux-wallpaperengine",
            Path("/opt/linux-wallpaperengine/linux-wallpaperengine"),
            Path("/usr/local/bin/linux-wallpaperengine"),
        ]
    )
    root = _project_root()
    if root:
        result.extend(
            [
                root / "vendor/linux-wallpaperengine/build/output/linux-wallpaperengine",
                root / "build/output/linux-wallpaperengine",
            ]
        )
    found = shutil.which("linux-wallpaperengine")
    if found:
        result.append(Path(found))
    return result


def find_engine_binary(explicit: str | None = None) -> Path | None:
    if explicit:
        candidate = Path(explicit).expanduser()
        return candidate if candidate.is_file() else None
    for candidate in engine_candidates():
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return candidate
    return None


def helper_candidates() -> list[Path]:
    root = _project_root()
    result = [
        Path.home() / ".local/bin/wallora-x11-helper",
        DATA_DIR / "wallora-x11-helper",
        # Older builds used this name.
        Path.home() / ".local/bin/wallora-gnome-helper",
    ]
    if root:
        result.extend([root / "native/wallora-x11-helper", root / "build/wallora-x11-helper"])
    return result


def find_x11_helper(explicit: str | None = None) -> Path | None:
    if explicit:
        candidate = Path(explicit).expanduser()
        return candidate if candidate.is_file() else None
    for candidate in helper_candidates():
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return candidate
    return None


