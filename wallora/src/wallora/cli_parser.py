"""Argument parser for the wallora command line."""

from __future__ import annotations

import argparse

from . import __version__
from .config import PRESETS
from .cli_daemon import cmd_restart, cmd_start, cmd_status, cmd_stop
from .cli_library import cmd_delete, cmd_downloads, cmd_get, cmd_list, cmd_properties_list
from .cli_playback import (
    cmd_apply,
    cmd_auto,
    cmd_clear,
    cmd_displays,
    cmd_pause,
    cmd_preset,
    cmd_property,
    cmd_reload,
    cmd_set,
    parse_setting_value,
)
from .cli_system import cmd_doctor, cmd_icons, cmd_info, cmd_kde_icons, cmd_picker


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="wallora",
        description="Wallpaper Engine for Linux (Steam Edition) controller",
    )
    parser.add_argument("--version", action="version", version=f"wallora {__version__}")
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
