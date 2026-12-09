"""Library commands: list, download, delete and properties of wallpapers."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys

from .catalog import Catalog, CatalogError, format_size
from .config import Config
from .engine import EngineError
from .steam import discover as discover_steam
from .cli_client import (
    DIM,
    ERR,
    OK,
    _print_steam_summary,
    _print_table,
    _print_wallpapers,
    _running,
    _short,
    paint,
    request,
)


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
        print(paint("Run `wallora downloads` to open Steam's download manager.", DIM))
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
