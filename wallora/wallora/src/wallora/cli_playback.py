"""Wallpaper and display commands: apply, pause, settings, presets, properties."""

from __future__ import annotations

from typing import Any
import argparse
import json

from .catalog import Catalog
from .config import Config
from .cli_client import BOLD, ERR, _print_table, _running, paint, request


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


def cmd_clear(args: argparse.Namespace) -> int:
    result = request("clear", display=args.display)
    print("Cleared: " + ", ".join(result.get("cleared") or []))
    return 0


def cmd_reload(args: argparse.Namespace) -> int:
    result = request("reload")
    print(f"Reloaded configuration; {result.get('displays')} display(s).")
    return 0
