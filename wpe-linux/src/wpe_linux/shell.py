"""Run small helper commands and return their stdout."""

from __future__ import annotations

import shutil
import subprocess


def run_text(argv: list[str]) -> str:
    """Stdout of ``argv`` stripped, or "" if the command is missing, fails or times out."""
    if not argv or shutil.which(argv[0]) is None:
        return ""
    try:
        result = subprocess.run(argv, timeout=2, capture_output=True, text=True, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return result.stdout.strip() if result.returncode == 0 else ""
