"""Opening the wallpaper picker window (GTK 4).

The wallpaper picker window (GTK 4). Requires PyGObject and a display; if they are missing,
the command reports it and exits with an error.
"""

from __future__ import annotations
from .i18n import LANGUAGE_RESTART_CODE, tr

import os
import sys
from typing import Callable


def run_picker(request: Callable[..., dict]) -> int:
    """Open the picker; returns the process exit code."""
    from . import gtk_common
    from . import i18n

    i18n.set_language(_saved_language())

    problem = gtk_common.display_problem() if gtk_common.available() else tr("нет PyGObject (GTK 4)")
    if problem:
        print(f"{tr('Окно выбора недоступно: ')}{problem}.")
        print(tr("Установите GTK 4: sudo dnf install gtk4 python3-gobject  "
              "(Debian/Ubuntu: sudo apt install gir1.2-gtk-4.0 python3-gi)"))
        return 1
    from .gtk_picker import run_gtk_picker

    code = run_gtk_picker(request)
    if code == LANGUAGE_RESTART_CODE:
        return _relaunch_picker()
    return code


def _saved_language() -> str:
    """The language the daemon stored in config.json; the picker only reads it."""
    from .config import Config
    from .i18n import DEFAULT_LANGUAGE

    try:
        return Config.load(create=False).data["ui"]["language"]
    except (OSError, ValueError, KeyError):
        return DEFAULT_LANGUAGE


def picker_command() -> tuple[list[str], dict[str, str] | None]:
    """How to start the picker again: the same program if it is executable, else python -m."""
    arg0 = sys.argv[0] if sys.argv else ""
    if arg0 and os.path.isfile(arg0) and os.access(arg0, os.X_OK):
        return [arg0, "picker"], None
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join(p for p in sys.path if p)
    return [sys.executable, "-m", "wallora", "picker"], env


def _relaunch_picker() -> int:
    """Replace this process with a fresh picker, so every window is built in the new language.

    The GTK application has already exited, so nothing else is left to clean up.
    """
    argv, env = picker_command()
    try:
        if env is None:
            os.execv(argv[0], argv)
        os.execve(argv[0], argv, env)
    except OSError as exc:
        print(f"{tr('Не удалось перезапустить окно: ')}{exc}")
        return 1
    return 0  # unreachable: exec replaces the process
