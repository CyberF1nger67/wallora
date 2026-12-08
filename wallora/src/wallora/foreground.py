"""Shared snapshot of the active window, written by the KWin bridge.

The KWin script reports window state to the daemon, which stores it in
``foreground.json`` in the runtime directory.  Only the bridge writes and
clears this file; the daemon reads window levels through
:mod:`wpe_linux.kwin_bridge`.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from . import paths


def state_path() -> Path:
    return paths.runtime_dir() / "foreground.json"


def write_state(data: dict) -> bool:
    """Atomically publish a snapshot for the daemon."""
    path = state_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".tmp")
        temporary.write_text(
            json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n",
            encoding="utf-8",
        )
        os.replace(temporary, path)
    except OSError:
        return False
    return True


def clear_state(source: str | None = None) -> None:
    """Remove the snapshot, but never delete one written by another helper."""
    if source is not None:
        data = read_raw_state()
        if data is None or str(data.get("source") or "") != source:
            return
    try:
        state_path().unlink()
    except OSError:
        pass


def read_raw_state() -> dict | None:
    """The snapshot as written by its helper, without any staleness check."""
    try:
        data = json.loads(state_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _kwin_desktop() -> bool:
    desktop = (os.environ.get("XDG_CURRENT_DESKTOP") or os.environ.get("DESKTOP_SESSION") or "").upper()
    return "KDE" in desktop or "PLASMA" in desktop
