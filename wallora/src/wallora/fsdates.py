"""Install dates of wallpapers: when their folders were created on disk.

Steam's manifest only records when a Workshop item was last updated, so the
install date is the creation (birth) time of the item's folder, read with
``stat``.  Filesystems without birth time report 0; callers then keep their
own fallback.
"""

from __future__ import annotations

import subprocess
from collections.abc import Iterable
from pathlib import Path

_CHUNK = 200  # paths per stat call, far below the argument-length limit


def birth_times(paths: Iterable[Path]) -> dict[Path, float]:
    """Creation time of each path (epoch seconds); paths without one are left out."""
    unique = sorted({Path(p) for p in paths}, key=str)
    result: dict[Path, float] = {}
    for start in range(0, len(unique), _CHUNK):
        chunk = [str(p) for p in unique[start:start + _CHUNK]]
        try:
            out = subprocess.run(
                ["stat", "-c", "%W\t%n", "--", *chunk],
                capture_output=True, text=True, timeout=15,
            )
        except (OSError, subprocess.SubprocessError):
            return result
        # stat exits non-zero when a path is gone; the lines it did print are still valid.
        for line in out.stdout.splitlines():
            value, _, name = line.partition("\t")
            try:
                born = int(value)
            except ValueError:
                continue
            if born > 0:
                result[Path(name)] = float(born)
    return result
