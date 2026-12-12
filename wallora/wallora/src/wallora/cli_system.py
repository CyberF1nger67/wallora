"""System commands: doctor, info, icons and the picker."""

from __future__ import annotations

import argparse
import json

from . import __version__, paths
from .config import Config
from .engine import EngineError, detect_session, choose_backend
from .steam import discover as discover_steam
from .cli_client import DIM, ERR, OK, WARN, _running, ensure_daemon, paint, request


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
        print("Если значки не появились, выполните `wallora kde-icons off`.")
    else:
        print("Выключено: обои Plasma восстановлены, обои Wallpaper Engine снова в слое bottom.")
    return 0


def cmd_picker(args: argparse.Namespace) -> int:
    from .picker_launch import run_picker

    if not ensure_daemon(quiet=False):
        return 1
    return run_picker(request)
