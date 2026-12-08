"""Открытие окна выбора обоев (GTK 4).

Окно выбора обоев (GTK 4). Нужны PyGObject и дисплей; если их нет,
команда сообщает об этом и завершается с ошибкой.
"""

from __future__ import annotations
from .i18n import tr

from typing import Callable


def run_picker(request: Callable[..., dict]) -> int:
    """Open the picker; returns the process exit code."""
    from . import gtk_common
    from . import i18n

    i18n.set_language(i18n.load_saved_language())

    problem = gtk_common.display_problem() if gtk_common.available() else tr("нет PyGObject (GTK 4)")
    if problem:
        print(f"{tr('Окно выбора недоступно: ')}{problem}.")
        print(tr("Установите GTK 4: sudo dnf install gtk4 python3-gobject  "
              "(Debian/Ubuntu: sudo apt install gir1.2-gtk-4.0 python3-gi)"))
        return 1
    from .gtk_picker import run_gtk_picker

    return run_gtk_picker(request)
