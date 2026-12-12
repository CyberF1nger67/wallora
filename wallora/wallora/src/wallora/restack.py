"""Keep the renderer surface above the desktop shell's own wallpaper.

Layer-shell surfaces that share a layer are stacked in the order they were created,
newest on top.  When the desktop shell (DankMaterialShell, Plasma, ...) creates its
wallpaper surface after the renderer, that wallpaper ends up above the renderer.
The same happens after the session is unlocked or resumed, because the shell
recreates its surfaces.  The daemon therefore recreates the renderer surfaces at
those moments.  This module provides the two detectors it uses.
"""

from __future__ import annotations

from pathlib import Path

# Process names of desktop shells that paint a wallpaper surface of their own.
SHELL_PROCESS_NAMES = frozenset({"quickshell", "qs", "dms", "plasmashell"})

# CLOCK_MONOTONIC does not advance during suspend, CLOCK_REALTIME does.  A gap this
# much larger than the monotonic time between two checks means the machine slept.
SLEEP_GAP_SECONDS = 15.0


def shell_pids(proc: Path = Path("/proc")) -> frozenset[int]:
    """PIDs of running desktop-shell processes, read from ``/proc/<pid>/comm``."""
    try:
        entries = list(proc.iterdir())
    except OSError:
        return frozenset()
    pids: set[int] = set()
    for entry in entries:
        if not entry.name.isdigit():
            continue
        try:
            name = (entry / "comm").read_text(encoding="utf-8").strip()
        except OSError:
            continue  # the process exited while we were looking
        if name in SHELL_PROCESS_NAMES:
            pids.add(int(entry.name))
    return frozenset(pids)


def slept_between(
    wall_before: float, mono_before: float, wall_now: float, mono_now: float
) -> bool:
    """True if the wall clock ran noticeably ahead of the monotonic clock: the machine was suspended."""
    return (wall_now - wall_before) - (mono_now - mono_before) > SLEEP_GAP_SECONDS
