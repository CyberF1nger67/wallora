"""Command line interface for wpe-linux / wpe-linux.

Two names are installed: ``wpe-linux`` manages the daemon and ``wpe-linux``
is the day-to-day wallpaper controller.  Both dispatch to this module.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from . import __version__, paths
from .catalog import Catalog, CatalogError, format_size
from .config import Config, PRESETS
from .engine import EngineError, detect_session, choose_backend
from .ipc import ControlError, send_request, socket_alive
from .steam import discover as discover_steam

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
    return [sys.executable, "-m", "wpe_linux"]


def _running() -> bool:
    return socket_alive(paths.socket_file(), timeout=0.6)


def ensure_daemon(quiet: bool = False) -> bool:
    """Start the daemon if needed.  Returns True when the socket is usable."""
    paths.ensure_runtime_dirs()
    if _running():
        return True
    command = _entrypoint("wpe-linux") + ["daemon", "--foreground"]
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
            raise SystemExit(paint("wpe-linux is not running. Start it with `wpe-linux start`.", WARN))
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
        f"{paint('wpe-linux', BOLD)} {result.get('version')}   "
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
# commands


def cmd_list(args: argparse.Namespace) -> int:
    if _running():
        result = request(
            "list",
            type=args.type,
            source=args.source,
            search=args.search,
            include_unsupported=not args.supported_only,
            missing=args.missing,
        )
        entries = result.get("wallpapers") or []
        steam = result.get("steam") or {}
        missing = result.get("missing") or []
    else:
        catalog = Catalog()
        entries = [
            entry.to_dict()
            for entry in catalog.list(
                wallpaper_type=args.type,
                source=args.source,
                search=args.search,
                include_unsupported=not args.supported_only,
            )
        ]
        steam = catalog.steam.to_dict()
        missing = [item.to_dict() for item in catalog.missing_items()]
    if args.json:
        print(json.dumps({"wallpapers": entries, "steam": steam, "missing": missing}, indent=2, ensure_ascii=False))
        return 0
    _print_wallpapers(entries, show_ids=not args.refs)
    print()
    _print_steam_summary(steam)
    if args.missing and missing:
        print()
        rows = [[item["id"], _short(item.get("title") or "not downloaded", 50), format_size(item.get("size") or 0)] for item in missing]
        _print_table(["MISSING ID", "TITLE", "SIZE"], rows)
    if steam.get("missing_count"):
        print(paint("Run `wpe-linux downloads` to open Steam's download manager.", DIM))
    return 0


def cmd_displays(args: argparse.Namespace) -> int:
    if _running():
        displays = request("displays")
    else:
        from .displays import detect

        displays = [d.to_dict() for d in detect()]
    if args.json:
        print(json.dumps(displays, indent=2))
        return 0
    rows = []
    for d in displays:
        rows.append(
            [
                d["name"],
                f"{d['width']}x{d['height']}+{d['x']}+{d['y']}",
                f"{d.get('scale', 1):g}",
                f"{d.get('refresh', 0):g}",
                "yes" if d.get("primary") else "",
            ]
        )
    _print_table(["DISPLAY", "GEOMETRY", "SCALE", "REFRESH", "PRIMARY"], rows)
    return 0


def cmd_apply(args: argparse.Namespace) -> int:
    overrides: dict[str, Any] = {}
    for key in ("fps", "volume", "scaling", "clamping", "hwdec", "layer"):
        value = getattr(args, key, None)
        if value is not None:
            overrides["clamping" if key == "clamping" else key] = value
    if args.muted:
        overrides["muted"] = True
    if args.unmuted:
        overrides["muted"] = False
    if args.no_audio_processing:
        overrides["audio_reactive"] = False
    if args.no_mouse:
        overrides["interactive"] = False
    if args.no_parallax:
        overrides["parallax"] = False
    result = request(
        "apply",
        auto_start=True,
        display=args.display,
        ref=args.wallpaper,
        overrides=overrides or None,
    )
    applied = result.get("applied") or {}
    targets = ", ".join(result.get("displays") or [])
    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return 0
    print(
        f"Applied {paint(applied.get('title') or args.wallpaper, BOLD)} "
        f"[{applied.get('type')}] to {paint(targets, BOLD)}"
    )
    errors = result.get("errors") or {}
    for name, message in errors.items():
        print(paint(f"{name}: {message}", ERR))
    return 1 if errors else 0


def cmd_auto(args: argparse.Namespace) -> int:
    catalog = Catalog()
    entries = [entry for entry in catalog.entries if entry.supported and entry.source != "default"]
    if not entries:
        print(paint("No supported wallpapers are installed.", ERR))
        return 1
    from .displays import detect, match_display

    displays = detect()
    if args.display and args.display not in {"all", "*"}:
        target = match_display(displays, args.display)
        targets = [target] if target else []
    else:
        targets = displays
    if not targets:
        print(paint("No displays detected.", ERR))
        return 1
    import random

    failures = 0
    for display in targets:
        entry = random.choice(entries)
        try:
            request("apply", auto_start=True, display=display.name, ref=entry.ref)
        except SystemExit:
            failures += 1
            continue
        print(f"{display.name}: {entry.title} [{entry.type}]")
    return 1 if failures else 0


def cmd_status(args: argparse.Namespace) -> int:
    if not _running():
        if args.json:
            print(json.dumps({"running": False}, indent=2))
        else:
            print(paint("wpe-linux is not running.", WARN))
            print("Start it with `wpe-linux daemon` or `systemctl --user start wpe-linux`.")
        return 1
    result = request("status")
    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return 0
    _print_status(result)
    return 0


def cmd_start(args: argparse.Namespace) -> int:
    if ensure_daemon(quiet=False):
        print(paint("wpe-linux is running.", OK))
        return 0
    return 1


def _daemon_pid() -> int | None:
    try:
        return int(paths.pid_file().read_text().strip())
    except (OSError, ValueError):
        return None


def _pid_alive(pid: int) -> bool:
    """True while *pid* runs; a zombie (exited but not reaped) counts as gone."""
    try:
        with open(f"/proc/{pid}/stat", encoding="utf-8") as handle:
            state = handle.read().rsplit(")", 1)[1].split()[0]
        return state != "Z"
    except (OSError, IndexError):
        return False


def _unit_active() -> bool:
    if not shutil.which("systemctl"):
        return False
    result = subprocess.run(
        ["systemctl", "--user", "is-active", "--quiet", "wpe-linux.service"],
        check=False,
    )
    return result.returncode == 0


def _kill_leftover_renderers() -> int:
    """Kill renderer/helper processes that survived the daemon. Returns the number killed."""
    from .engine import kill_stray_renderers

    config = Config.load()
    killed = 0
    binary = paths.find_engine_binary(config.engine.get("binary"))
    helper = paths.find_x11_helper()
    for path in (binary, helper):
        if path is not None:
            killed += len(kill_stray_renderers(path, set()))
    return killed


def cmd_stop(args: argparse.Namespace) -> int:
    pid = _daemon_pid()
    if _unit_active():
        # Stop through systemd: a plain exit would be restarted by Restart=on-failure
        # only if the daemon crashed, and systemd knows the unit is meant to be off.
        subprocess.run(["systemctl", "--user", "stop", "wpe-linux.service"], check=False)
    elif _running():
        request("stop", auto_start=False)
    else:
        print("wpe-linux is not running.")

    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        if not _running() and not (pid and _pid_alive(pid)):
            break
        time.sleep(0.1)

    if _running() or (pid and _pid_alive(pid)):
        print("wpe-linux did not stop in time. See the daemon log.")
        return 1

    killed = _kill_leftover_renderers()
    if killed:
        print(f"Killed {killed} leftover renderer process group(s).")
    print("wpe-linux stopped.")
    return 0


def cmd_restart(args: argparse.Namespace) -> int:
    if _running():
        request("restart", display=args.display)
        print("Renderers restarted.")
        return 0
    return cmd_start(args)


def cmd_pause(args: argparse.Namespace) -> int:
    request("pause" if args.pause else "resume")
    print("Paused." if args.pause else "Resumed.")
    return 0


def parse_setting_value(text: str):
    """Turn a command-line value into bool, int or str."""
    lowered = text.strip().lower()
    if lowered in {"true", "yes", "on", "1"}:
        return True
    if lowered in {"false", "no", "off", "0"}:
        return False
    try:
        return int(text)
    except ValueError:
        return text


def cmd_set(args: argparse.Namespace) -> int:
    result = request("set", key=args.key, value=args.value, display=args.display)
    print(f"{result.get('key')} = {result.get('value')} for {', '.join(result.get('displays') or [])}")
    return 0


def cmd_preset(args: argparse.Namespace) -> int:
    result = request("preset", auto_start=True, preset=args.preset, display=args.display)
    print(f"Preset {paint(args.preset, BOLD)} applied: {result.get('values')}")
    return 0


def cmd_property(args: argparse.Namespace) -> int:
    if args.value is None:
        # Show current overrides from config.
        config = Config.load()
        name = args.display
        if not name or name in {"primary", "default"}:
            from .displays import detect, primary as primary_display

            found = detect()
            target = primary_display(found)
            name = target.name if target else "primary"
        entry = config.display(name)
        properties = entry.get("properties") or {}
        if args.json:
            print(json.dumps(properties, indent=2, ensure_ascii=False))
        elif properties:
            for key, value in properties.items():
                print(f"{key} = {value}")
        else:
            print(f"No property overrides for {name}.")
        return 0
    key, _, value = args.value.partition("=")
    if not _:
        print(paint("Expected KEY=VALUE", ERR))
        return 2
    request("property", display=args.display, key=key, value=value)
    print(f"{args.display or 'primary'}: {key} = {value}")
    return 0


def cmd_properties_list(args: argparse.Namespace) -> int:
    """Ask the renderer for a wallpaper's adjustable properties."""
    from .engine import engine_environment, resolve_engine

    config = Config.load()
    steam = discover_steam()
    catalog = Catalog(steam)
    try:
        entry = catalog.resolve(args.wallpaper)
        resolved = resolve_engine(config, steam)
    except (CatalogError, EngineError) as exc:
        print(paint(str(exc), ERR))
        return 1
    command = [
        str(resolved.binary),
        "--assets-dir",
        str(resolved.assets),
        "--list-properties",
        "--bg",
        str(entry.path),
    ]
    env = engine_environment(resolved.binary)
    try:
        completed = subprocess.run(command, capture_output=True, text=True, timeout=30, env=env)
    except (OSError, subprocess.TimeoutExpired) as exc:
        print(paint(f"Cannot query properties: {exc}", ERR))
        return 1
    output = (completed.stdout or "") + (completed.stderr or "")
    if args.json:
        print(json.dumps({"returncode": completed.returncode, "output": output}, indent=2))
    else:
        print(output.strip())
    return 0 if completed.returncode == 0 else 1


def cmd_clear(args: argparse.Namespace) -> int:
    result = request("clear", display=args.display)
    print("Cleared: " + ", ".join(result.get("cleared") or []))
    return 0


def cmd_delete(args: argparse.Namespace) -> int:
    """Delete a wallpaper's files. Shows what will go first and asks before deleting."""
    from .daemon import Daemon
    from .engine import EngineError

    def run(confirm: bool) -> dict:
        if _running():
            return request("delete", ref=args.ref, confirm=confirm)
        try:
            return Daemon(foreground=True).delete_wallpaper(args.ref, confirm=confirm)
        except EngineError as exc:
            raise SystemExit(paint(str(exc), ERR))

    plan = run(False)
    print(f"Обои: {plan.get('title')}")
    print(f"Папка: {plan.get('path')}")
    if plan.get("displays"):
        print(f"Сейчас показываются на: {', '.join(plan['displays'])} (будут сняты)")
    if plan.get("steam_note"):
        print(plan["steam_note"])
    if not args.yes:
        if not sys.stdin.isatty():
            print("Чтобы удалить, добавьте --yes.")
            return 1
        answer = input("Удалить эту папку? [y/N] ").strip().lower()
        if answer not in {"y", "yes", "д", "да"}:
            print("Отменено.")
            return 0
    result = run(True)
    print(paint(f"Удалено: {result.get('path')}", OK))
    return 0


def cmd_doctor(args: argparse.Namespace) -> int:
    if _running():
        checks = request("doctor")
    else:
        from .daemon import Daemon

        checks = Daemon(foreground=True).doctor()
    if args.json:
        print(json.dumps(checks, indent=2, ensure_ascii=False))
        return 0
    bad = 0
    for check in checks:
        ok = check.get("ok")
        mark = paint("OK  ", OK) if ok else (paint("WARN", WARN) if ok is None else paint("FAIL", ERR))
        if ok is False:
            bad += 1
        print(f"[{mark}] {check.get('id')}: {check.get('detail')}")
        if ok is False and check.get("fix"):
            print(paint(f"       -> {check['fix']}", DIM))
    print()
    if bad:
        print(paint(f"{bad} check(s) need attention.", WARN))
        return 1
    print(paint("All checks passed.", OK))
    return 0


def cmd_get(args: argparse.Namespace) -> int:
    """Open a Workshop item in Steam so the user can subscribe; Steam then downloads it."""
    from .workshop import open_workshop_item

    ok, message = open_workshop_item(args.item)
    print(message if ok else paint(message, ERR))
    return 0 if ok else 2


def cmd_downloads(args: argparse.Namespace) -> int:
    if _running():
        result = request("open-downloads")
    else:
        steam = discover_steam()
        if not steam.missing:
            print("All subscribed Workshop items are downloaded.")
            return 0
        if not shutil.which("steam"):
            print(paint("The steam command was not found.", ERR))
            return 1
        subprocess.Popen(
            ["steam", "steam://open/downloads"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        result = {"opened": True, "missing": len(steam.missing)}
    print(f"Opened Steam downloads ({result.get('missing', 0)} item(s) pending).")
    return 0


def cmd_reload(args: argparse.Namespace) -> int:
    result = request("reload")
    print(f"Reloaded configuration; {result.get('displays')} display(s).")
    return 0


def cmd_icons(args: argparse.Namespace) -> int:
    from . import desktop_icons

    if not detect_session().is_gnome:
        print("Это не GNOME: значки рабочего стола рисует сам рабочий стол (KDE, Cinnamon и т.д.).")
        return 0
    result = desktop_icons.ensure_enabled()
    if not result["tool"]:
        print("Не найдена команда gnome-extensions. Установите пакет gnome-shell (gnome-extensions).")
        return 1
    if result["action"] == "enabled":
        print(f"Включено расширение значков: {result.get('target')}")
        return 0
    if result["enabled"]:
        names = ", ".join(item["uuid"] for item in result["providers"] if item["enabled"])
        print(f"Значки рабочего стола уже включены: {names}")
        return 0
    print(desktop_icons.INSTALL_HINT)
    return 1


def cmd_kde_icons(args: argparse.Namespace) -> int:
    enable = args.state == "on"
    request("set-global", values={"kde_icons": enable})
    if enable:
        print("Включено: обои в слое background, собственные обои Plasma сделаны прозрачными.")
        print("Если значки не появились, выполните `wpe-linux kde-icons off`.")
    else:
        print("Выключено: обои Plasma восстановлены, обои Wallpaper Engine снова в слое bottom.")
    return 0


def cmd_info(args: argparse.Namespace) -> int:
    steam = discover_steam()
    session = detect_session()
    try:
        backend = choose_backend(requested=Config.load().engine.get("backend", "auto"))
    except EngineError as exc:
        backend = f"error: {exc}"
    data = {
        "version": __version__,
        "session": {
            "type": session.session_type,
            "desktop": session.desktop,
            "wayland": session.wayland,
            "x11": session.x11,
            "display": session.display,
        },
        "backend": backend,
        "engine": str(paths.find_engine_binary() or ""),
        "helper": str(paths.find_x11_helper() or ""),
        "config": str(paths.config_file()),
        "socket": str(paths.socket_file()),
        "steam": steam.to_dict(),
    }
    if args.json:
        print(json.dumps(data, indent=2, ensure_ascii=False))
        return 0
    print(json.dumps(data, indent=2, ensure_ascii=False))
    return 0


# ---------------------------------------------------------------------------
# parser


def cmd_picker(args: argparse.Namespace) -> int:
    from .picker import run_picker

    if not ensure_daemon(quiet=False):
        return 1
    return run_picker(request)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="wpe-linux",
        description="Wallpaper Engine for Linux (Steam Edition) controller",
    )
    parser.add_argument("--version", action="version", version=f"wpe-linux {__version__}")
    sub = parser.add_subparsers(dest="command")

    p = sub.add_parser("list", help="list installed and subscribed wallpapers")
    p.add_argument("--type", choices=["scene", "video", "web", "application", "unknown"])
    p.add_argument("--source", choices=["workshop", "default", "local"])
    p.add_argument("--search", "-s")
    p.add_argument("--supported-only", action="store_true")
    p.add_argument("--missing", action="store_true", help="show subscribed items Steam has not downloaded")
    p.add_argument("--refs", action="store_true", help="show full references instead of numeric ids")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_list)

    p = sub.add_parser("displays", help="list connected outputs")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_displays)

    p = sub.add_parser("apply", help="assign a wallpaper to a display")
    p.add_argument("wallpaper", help="workshop id, title, path, or 'random'")
    p.add_argument("--display", "-d", default="all", help="display name, 'primary' or 'all'")
    p.add_argument("--fps", type=int)
    p.add_argument("--volume", type=int)
    p.add_argument("--scaling", choices=["fill", "fit", "stretch", "default"])
    p.add_argument("--clamping", choices=["clamp", "border", "repeat"])
    p.add_argument("--hwdec", choices=["auto", "no", "nvdec-copy"])
    p.add_argument("--layer", choices=["auto", "background", "bottom", "top", "overlay"])
    p.add_argument("--muted", action="store_true")
    p.add_argument("--unmuted", action="store_true")
    p.add_argument("--no-audio-processing", action="store_true")
    p.add_argument("--no-mouse", action="store_true")
    p.add_argument("--no-parallax", action="store_true")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_apply)

    p = sub.add_parser("auto", help="pick a random supported wallpaper per display")
    p.add_argument("--display", "-d", default="all")
    p.set_defaults(func=cmd_auto)

    p = sub.add_parser("status", help="show daemon and renderer status")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_status)

    p = sub.add_parser("start", help="start the background daemon")
    p.set_defaults(func=cmd_start)

    p = sub.add_parser("stop", help="stop the daemon and all renderers")
    p.set_defaults(func=cmd_stop)

    p = sub.add_parser("restart", help="restart renderers (or the daemon)")
    p.add_argument("--display", "-d")
    p.set_defaults(func=cmd_restart)

    p = sub.add_parser("pause", help="pause rendering")
    p.set_defaults(func=lambda a: cmd_pause(argparse.Namespace(pause=True)))
    p = sub.add_parser("resume", help="resume rendering")
    p.set_defaults(func=lambda a: cmd_pause(argparse.Namespace(pause=False)))

    p = sub.add_parser("fps", help="set the frame-rate limit")
    p.add_argument("value", type=int)
    p.add_argument("--display", "-d")
    p.set_defaults(func=lambda a: cmd_set(argparse.Namespace(key="fps", value=max(1, min(480, a.value)), display=a.display)))

    p = sub.add_parser("volume", help="set wallpaper audio volume (0-100)")
    p.add_argument("value", type=int)
    p.add_argument("--display", "-d")
    p.set_defaults(func=lambda a: cmd_set(argparse.Namespace(key="volume", value=max(0, min(100, a.value)), display=a.display)))

    p = sub.add_parser("mute", help="mute wallpaper audio")
    p.add_argument("--display", "-d")
    p.set_defaults(func=lambda a: cmd_set(argparse.Namespace(key="muted", value=True, display=a.display)))

    p = sub.add_parser("unmute", help="unmute wallpaper audio")
    p.add_argument("--display", "-d")
    p.set_defaults(func=lambda a: cmd_set(argparse.Namespace(key="muted", value=False, display=a.display)))

    p = sub.add_parser("audio", help="enable or disable audio-reactive processing")
    p.add_argument("state", choices=["on", "off"])
    p.add_argument("--display", "-d")
    p.set_defaults(
        func=lambda a: cmd_set(
            argparse.Namespace(key="audio_reactive", value=a.state == "on", display=a.display)
        )
    )

    p = sub.add_parser("preset", help="apply performance/balanced/quality preset")
    p.add_argument("preset", choices=list(PRESETS))
    p.add_argument("--display", "-d")
    p.set_defaults(func=cmd_preset)

    p = sub.add_parser("property", help="set or show a wallpaper property override")
    p.add_argument("value", nargs="?", help="KEY=VALUE; omit to show overrides")
    p.add_argument("--display", "-d")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_property)

    p = sub.add_parser("properties", help="ask the renderer for a wallpaper's properties")
    p.add_argument("wallpaper")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_properties_list)

    p = sub.add_parser("delete", help="delete a wallpaper's files from disk (asks first)")
    p.add_argument("ref", help="wallpaper id or title")
    p.add_argument("--yes", action="store_true", help="delete without asking")
    p.set_defaults(func=cmd_delete)

    p = sub.add_parser("clear", help="remove the wallpaper from a display")
    p.add_argument("--display", "-d", default="all")
    p.set_defaults(func=cmd_clear)

    p = sub.add_parser("doctor", help="diagnose the installation")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_doctor)

    p = sub.add_parser("downloads", help="open Steam's Workshop download manager")
    p.set_defaults(func=cmd_downloads)

    p = sub.add_parser("get", help="open a Workshop wallpaper in Steam to subscribe and download it")
    p.add_argument("item", help="Workshop id or steamcommunity link")
    p.set_defaults(func=cmd_get)

    p = sub.add_parser("reload", help="reload config and rescan Steam")
    p.set_defaults(func=cmd_reload)

    p = sub.add_parser("set", help="change a global or per-display setting, e.g. fullscreen_action unload")
    p.add_argument("key", help="setting name, for example fps, fullscreen_action or fullscreen_check")
    p.add_argument("value", type=parse_setting_value, help="new value")
    p.add_argument("--display", "-d", default=None, help="limit the change to one display")
    p.set_defaults(func=cmd_set)

    p = sub.add_parser("picker", help="open the graphical wallpaper picker")
    p.set_defaults(func=cmd_picker)

    p = sub.add_parser("icons", help="enable GNOME desktop icons (Desktop Icons NG extension)")
    p.set_defaults(func=cmd_icons)

    p = sub.add_parser("kde-icons", help="show KDE Plasma desktop icons over the wallpaper (experimental)")
    p.add_argument("state", choices=["on", "off"])
    p.set_defaults(func=cmd_kde_icons)

    p = sub.add_parser("info", help="show environment and Steam discovery details")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_info)

    return parser


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)

    # `wpe-linux daemon` is handled here as well so both entry points are
    # interchangeable.
    if argv and argv[0] == "daemon":
        return daemon_main(argv[1:])

    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "command", None):
        parser.print_help()
        return 2
    try:
        return int(args.func(args) or 0)
    except KeyboardInterrupt:
        return 130
    except BrokenPipeError:
        return 0


def daemon_main(argv: list[str]) -> int:
    import logging

    parser = argparse.ArgumentParser(prog="wpe-linux daemon", description="Wallpaper Engine for Linux daemon")
    parser.add_argument("--foreground", "-f", action="store_true", default=True)
    parser.add_argument("--config", type=Path)
    parser.add_argument("--verbose", "-v", action="store_true")
    parser.add_argument("--version", action="version", version=f"wpe-linux {__version__}")
    args = parser.parse_args(argv)

    paths.ensure_runtime_dirs()
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        stream=sys.stderr,
    )
    from . import instance
    from .daemon import Daemon

    if not instance.acquire():
        print("wpe-linux is already running.", file=sys.stderr)
        return 0
    daemon = Daemon(config_path=args.config, foreground=True)
    return daemon.run()


if __name__ == "__main__":
    raise SystemExit(main())
