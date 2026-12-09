"""Client side of the CLI: talks to the daemon and prints results.

Colours, the auto-start helper, the JSON request wrapper and the table
printers.  Command handlers live in the ``cli_*`` modules.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

from . import paths
from .ipc import ControlError, send_request, socket_alive

OK = "\033[32m"
WARN = "\033[33m"
ERR = "\033[31m"
DIM = "\033[2m"
BOLD = "\033[1m"
RESET = "\033[0m"


def _colour_enabled() -> bool:
    return sys.stdout.isatty() and os.environ.get("NO_COLOR") is None


def paint(text: str, colour: str) -> str:
    if not _colour_enabled():
        return text
    return f"{colour}{text}{RESET}"


def _entrypoint(name: str) -> list[str]:
    """Best way to re-execute this installation."""
    script = Path(sys.argv[0]).resolve()
    sibling = script.parent / name
    if sibling.is_file() and os.access(sibling, os.X_OK) and sibling != script:
        return [str(sibling)]
    env_path = os.environ.get("WPE_LAUNCHER")
    if env_path and Path(env_path).is_file():
        return [env_path]
    return [sys.executable, "-m", "wallora"]


def _running() -> bool:
    return socket_alive(paths.socket_file(), timeout=0.6)


def ensure_daemon(quiet: bool = False) -> bool:
    """Start the daemon if needed.  Returns True when the socket is usable."""
    paths.ensure_runtime_dirs()
    if _running():
        return True
    command = _entrypoint("wallora") + ["daemon", "--foreground"]
    paths.log_dir().mkdir(parents=True, exist_ok=True)
    log_path = paths.log_dir() / "daemon.log"
    log = open(log_path, "ab", buffering=0)
    stamp = time.strftime("%Y-%m-%d %H:%M:%S").encode()
    log.write(f"\n===== {stamp.decode()} starting daemon =====\n".encode())
    env = os.environ.copy()
    env.setdefault("PYTHONUNBUFFERED", "1")
    try:
        subprocess.Popen(
            command,
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
            start_new_session=True,
            env=env,
            cwd=str(Path.home()),
        )
    except OSError as exc:
        if not quiet:
            print(paint(f"Cannot start daemon: {exc}", ERR), file=sys.stderr)
        return False
    finally:
        log.close()
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        if _running():
            if not quiet:
                print(paint("Daemon started.", DIM), file=sys.stderr)
            return True
        time.sleep(0.15)
    if not quiet:
        print(paint(f"Daemon did not start. See {log_path}", ERR), file=sys.stderr)
    return False


def request(command: str, auto_start: bool = False, **payload) -> dict:
    """Send one command to the daemon.

    Only commands that mean "make wallpapers appear" start a stopped daemon
    (pass auto_start=True). Everything else, including status and listing
    commands, must not bring back wallpapers the user turned off.
    """
    if not _running():
        if not auto_start:
            raise SystemExit(paint("wallora is not running. Start it with `wallora start`.", WARN))
        if not ensure_daemon():
            raise SystemExit(1)
    try:
        response = send_request(paths.socket_file(), {"cmd": command, **payload})
    except (OSError, ControlError) as exc:
        raise SystemExit(paint(f"Cannot talk to the daemon: {exc}", ERR))
    if not response.get("ok"):
        raise SystemExit(paint(str(response.get("error") or "Command failed"), ERR))
    return response.get("result", {})


# ---------------------------------------------------------------------------
# formatting helpers


def _print_table(headers: list[str], rows: list[list[str]], widths: list[int] | None = None) -> None:
    if not rows:
        return
    widths = widths or [
        max(len(str(row[i])) for row in ([headers] + rows)) for i in range(len(headers))
    ]
    header = "  ".join(str(headers[i]).ljust(widths[i]) for i in range(len(headers)))
    print(paint(header, BOLD))
    for row in rows:
        print("  ".join(str(row[i]).ljust(widths[i]) for i in range(len(headers))))


def _short(text: str, limit: int) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= limit else text[: max(1, limit - 1)] + "…"


def _print_wallpapers(entries: list[dict], show_ids: bool = True) -> None:
    rows = []
    for entry in entries:
        ref = entry.get("id") if show_ids and entry.get("id") else entry.get("ref")
        rows.append(
            [
                str(ref),
                _short(entry.get("title") or "?", 44),
                entry.get("type") or "?",
                entry.get("source") or "?",
                "yes" if entry.get("supported") else "no",
                "yes" if entry.get("audio") else "",
            ]
        )
    _print_table(["ID / REF", "TITLE", "TYPE", "SOURCE", "OK", "AUDIO"], rows)


def _print_steam_summary(steam: dict) -> None:
    if not steam:
        return
    installed = steam.get("installed_count", 0)
    subscribed = steam.get("subscription_count", 0)
    missing = steam.get("missing_count", 0)
    print(
        f"Steam Workshop: {installed} installed, {subscribed} subscribed, "
        f"{paint(str(missing) + ' not downloaded', WARN if missing else DIM)}"
    )
    for warning in steam.get("warnings") or []:
        print(paint(f"  ! {warning}", WARN))


def _print_status(result: dict) -> None:
    print(
        f"{paint('wallora', BOLD)} {result.get('version')}   "
        f"pid {result.get('pid')}   uptime {result.get('uptime')}s   "
        f"backend {paint(str(result.get('backend')), BOLD)}"
    )
    engine = result.get("engine") or {}
    print(f"Renderer: {engine.get('binary') or paint('not found', ERR)}")
    print(f"Assets:   {engine.get('assets') or paint('not found', ERR)}")
    session = result.get("session") or {}
    print(
        f"Session:  {session.get('session_type')} / {session.get('desktop') or 'unknown'}"
        + (" (paused)" if result.get("paused") else "")
        + (" (battery)" if result.get("battery_paused") else "")
    )
    _print_steam_summary(result.get("steam") or {})
    catalog = result.get("catalog") or {}
    by_type = catalog.get("by_type") or {}
    print(
        f"Catalog:  {catalog.get('total', 0)} wallpapers, "
        f"{catalog.get('supported', 0)} supported "
        f"(scene {by_type.get('scene', 0)}, video {by_type.get('video', 0)}, web {by_type.get('web', 0)})"
    )
    displays = result.get("displays") or []
    print()
    if not displays:
        print(paint("No displays detected.", WARN))
        return
    rows = []
    for item in displays:
        display = item.get("display") or {}
        process = item.get("process") or {}
        wallpaper = item.get("wallpaper") or {}
        window = item.get("window") or {}
        state = process.get("state", "not running")
        error = item.get("error")
        level = window.get("level", "none")
        if level == "none":
            window_text = "—"
        else:
            window_text = f"{level} → {window.get('action', 'none')}"
        rows.append(
            [
                display.get("name", "?"),
                f"{display.get('width')}x{display.get('height')}+{display.get('x')}+{display.get('y')}",
                _short(wallpaper.get("title") or "—", 34),
                wallpaper.get("type") or "",
                state if not error else paint("error", ERR),
                str(process.get("fps") or ""),
                window_text,
            ]
        )
    _print_table(["DISPLAY", "GEOMETRY", "WALLPAPER", "TYPE", "STATE", "FPS", "WINDOW"], rows)
    for item in displays:
        if item.get("error"):
            print(paint(f"  {item['display'].get('name')}: {item['error']}", ERR))
    errors = result.get("errors") or {}
    for name, message in errors.items():
        if not any(item.get("display", {}).get("name") == name for item in displays):
            print(paint(f"  {name}: {message}", ERR))
    warnings = result.get("warnings") or []
    for warning in warnings:
        print(paint(f"! {warning}", WARN))


# ---------------------------------------------------------------------------
