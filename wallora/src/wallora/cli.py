"""Command line interface for wallora / wallora.

Two names are installed: ``wallora`` manages the daemon and ``wallora``
is the day-to-day wallpaper controller.  Both dispatch to this module.

The command implementations live in the cli_* modules; this module holds the entry
points and re-exports the names that other code imports from here.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__, paths
from .cli_parser import build_parser
from .cli_playback import parse_setting_value

__all__ = ["build_parser", "main", "daemon_main", "parse_setting_value"]


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)

    # `wallora daemon` is handled here as well so both entry points are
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

    parser = argparse.ArgumentParser(prog="wallora daemon", description="Wallpaper Engine for Linux daemon")
    parser.add_argument("--foreground", "-f", action="store_true", default=True)
    parser.add_argument("--config", type=Path)
    parser.add_argument("--verbose", "-v", action="store_true")
    parser.add_argument("--version", action="version", version=f"wallora {__version__}")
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
        print("wallora is already running.", file=sys.stderr)
        return 0
    daemon = Daemon(config_path=args.config, foreground=True)
    return daemon.run()


if __name__ == "__main__":
    raise SystemExit(main())
