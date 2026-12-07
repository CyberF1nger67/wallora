"""Shrink video wallpapers to the size of the monitor they are shown on.

A 4K video on a 1080p output keeps 4K decoded frames in VRAM for no visible gain.
The first time a video wallpaper is shown on a monitor it is re-encoded once to that
monitor's height and cached. Later starts reuse the cached copy. Any problem falls
back to the original file, so a wallpaper never fails because of this step.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import shutil
import subprocess
from pathlib import Path

from . import paths

LOG = logging.getLogger("wpe-linux.transcode")

# Re-encode only when the source is taller than the monitor.
# Bump the version to invalidate every cached copy after changing the encoder settings.
CACHE_VERSION = "1"
TIMEOUT_SECONDS = 900

# Preferred encoders in order. H.264 decodes in hardware almost everywhere; VP9 is the fallback
# for ffmpeg builds without libx264 (Fedora's ffmpeg-free).
ENCODERS = (
    {
        "name": "libx264",
        "container": "mp4",
        "args": ["-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p",
                 "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart"],
    },
    {
        "name": "libvpx-vp9",
        "container": "webm",
        "args": ["-c:v", "libvpx-vp9", "-crf", "34", "-b:v", "0", "-deadline", "realtime",
                 "-cpu-used", "6", "-c:a", "libopus", "-b:a", "96k"],
    },
)


def _probe_height(source: Path) -> int | None:
    ffprobe = shutil.which("ffprobe")
    if ffprobe is None:
        return None
    try:
        out = subprocess.run(
            [ffprobe, "-v", "error", "-select_streams", "v:0",
             "-show_entries", "stream=height", "-of", "csv=p=0", str(source)],
            capture_output=True, text=True, timeout=30, check=True,
        ).stdout.strip()
        return int(out.splitlines()[0])
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        return None


def _cache_root() -> Path:
    return paths.CACHE_DIR / "video"


def _cache_key(source: Path, height: int) -> str:
    stat = source.stat()
    raw = f"{CACHE_VERSION}|{source.resolve()}|{stat.st_size}|{stat.st_mtime_ns}|{height}"
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:20]


def _encode(source: Path, target: Path, height: int) -> bool:
    for encoder in ENCODERS:
        out = target.with_name(f"video.{encoder['container']}")
        if out.exists():
            out.unlink()
        command = [
            "ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
            "-i", str(source),
            "-vf", f"scale=-2:{height}",
            *encoder["args"],
            str(out),
        ]
        try:
            subprocess.run(command, check=True, timeout=TIMEOUT_SECONDS,
                           stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
            if out.is_file() and out.stat().st_size > 0:
                LOG.info("encoded %s with %s", source.name, encoder["name"])
                return True
        except (OSError, subprocess.SubprocessError) as exc:
            LOG.warning("%s failed for %s: %s", encoder["name"], source.name, exc)
    return False


def prepared_path(wallpaper, height: int) -> Path:
    """Folder to render for *wallpaper* on a monitor of *height* pixels.

    Returns the original folder unless it is a video taller than the monitor, in which
    case a cached, smaller copy is returned (created on first use).
    """
    original = wallpaper.path
    if getattr(wallpaper, "type", None) != "video" or not getattr(wallpaper, "file", None):
        return original
    if not shutil.which("ffmpeg") or height <= 0:
        return original

    source = original / wallpaper.file
    if not source.is_file():
        return original
    source_height = _probe_height(source)
    if source_height is None or source_height <= height:
        return original

    key = _cache_key(source, height)
    final = _cache_root() / key
    if (final / "project.json").is_file():
        return final

    LOG.info("preparing %s for a %dp monitor (first time only)", wallpaper.title, height)
    root = _cache_root()
    root.mkdir(parents=True, exist_ok=True)
    work = root / f".{key}.tmp"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    try:
        if not _encode(source, work / "video", height):
            shutil.rmtree(work, ignore_errors=True)
            return original

        out_name = next(p.name for p in work.iterdir() if p.name.startswith("video."))
        project = json.loads((original / "project.json").read_text(encoding="utf-8"))
        project["file"] = out_name
        (work / "project.json").write_text(json.dumps(project, ensure_ascii=False, indent=2),
                                           encoding="utf-8")
        preview = project.get("preview")
        if preview and (original / str(preview)).is_file():
            shutil.copy2(original / str(preview), work / str(preview))

        shutil.rmtree(final, ignore_errors=True)
        os.replace(work, final)
        return final
    except (OSError, ValueError) as exc:
        LOG.warning("could not prepare %s: %s", wallpaper.title, exc)
        shutil.rmtree(work, ignore_errors=True)
        return original
