"""Building the engine offline: vendored sources are used as they are, CEF comes from a local archive."""

from __future__ import annotations

import os
import platform
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / "scripts" / "lib" / "engine_source.sh"
PREAMBLE = """
set -euo pipefail
say()  {{ echo "say: $*"; }}
warn() {{ echo "warn: $*" >&2; }}
need() {{ command -v "$1" >/dev/null 2>&1 || exit 1; }}
SOURCE={source!r}
REF={ref!r}
DEFAULT_REF=a0ddce586e9ff12e9d31ca6b103f6036cc1b68fe
UPSTREAM=https://example.invalid/linux-wallpaperengine.git
CEF_TARBALL={tarball!r}
source {lib!r}
"""

# A fake git that records its calls and fails, so a test can see whether git was used at all.
FAKE_GIT = """#!/bin/sh
echo "$*" >> "$FAKE_GIT_LOG"
exit 99
"""


def run_bash(body: str, *, source: str, ref: str = "a0ddce586e9ff12e9d31ca6b103f6036cc1b68fe",
             tarball: str = "", git_dir: Path | None = None) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    if git_dir is not None:
        env["PATH"] = f"{git_dir}{os.pathsep}{env['PATH']}"
        env["FAKE_GIT_LOG"] = str(git_dir / "calls.log")
    script = PREAMBLE.format(source=source, ref=ref, tarball=tarball, lib=str(LIB)) + body
    return subprocess.run(["bash", "-c", script], capture_output=True, text=True, env=env)


def fake_git(tmp: Path) -> Path:
    bin_dir = tmp / "bin"
    bin_dir.mkdir()
    git = bin_dir / "git"
    git.write_text(FAKE_GIT, encoding="utf-8")
    git.chmod(0o755)
    return bin_dir


class PrepareSourceTest(unittest.TestCase):
    def test_vendored_copy_is_used_without_touching_git(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            engine = tmp / "engine-src"
            (engine / "src").mkdir(parents=True)
            bin_dir = fake_git(tmp)
            result = run_bash("prepare_source\necho done", source=str(engine), git_dir=bin_dir)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("vendored", result.stdout)
            self.assertFalse((bin_dir / "calls.log").exists(), "git must not be called for a vendored copy")

    def test_missing_source_is_the_only_case_that_clones(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            bin_dir = fake_git(tmp)
            result = run_bash("prepare_source", source=str(tmp / "absent"), git_dir=bin_dir)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("clone", (bin_dir / "calls.log").read_text(encoding="utf-8"))

    def test_non_engine_directory_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            (tmp / "stray.txt").write_text("x", encoding="utf-8")
            result = run_bash("prepare_source", source=str(tmp))
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("neither a vendored engine copy", result.stderr)

    def test_ref_is_ignored_with_a_warning_for_vendored_sources(self):
        with tempfile.TemporaryDirectory() as tmp:
            engine = Path(tmp) / "engine-src"
            (engine / "src").mkdir(parents=True)
            result = run_bash("prepare_source", source=str(engine), ref="deadbeef")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("--ref is ignored", result.stderr)


class StageCefTest(unittest.TestCase):
    VERSION = "135.0.17+gcbc1c5b+chromium-135.0.7049.52"

    def _engine(self, tmp: Path) -> Path:
        engine = tmp / "engine-src"
        engine.mkdir()
        (engine / "CMakeLists.txt").write_text(f'set(CEF_VERSION "{self.VERSION}")\n', encoding="utf-8")
        return engine

    def test_archive_is_placed_where_cmake_looks_for_it(self):
        machine = {"x86_64": "linux64", "aarch64": "linuxarm64"}.get(platform.machine())
        if machine is None:
            self.skipTest(f"no CEF platform mapping for {platform.machine()}")
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            engine = self._engine(tmp)
            archive = tmp / "download.tar.bz2"
            archive.write_bytes(b"cef")
            result = run_bash("stage_cef", source=str(engine), tarball=str(archive))
            self.assertEqual(result.returncode, 0, result.stderr)
            name = f"cef_binary_{self.VERSION}_{machine}.tar.bz2"
            staged = engine / "build" / "cef" / name
            self.assertTrue(staged.is_file(), staged)
            self.assertEqual(staged.read_bytes(), b"cef")

    def test_missing_archive_stops_before_cmake_would_download(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            engine = self._engine(tmp)
            result = run_bash("stage_cef", source=str(engine), tarball=str(tmp / "nope.tar.bz2"))
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("CEF archive not found", result.stderr)

    def test_nothing_happens_without_a_tarball(self):
        with tempfile.TemporaryDirectory() as tmp:
            engine = self._engine(Path(tmp))
            result = run_bash("stage_cef", source=str(engine), tarball="")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertFalse((engine / "build").exists())


if __name__ == "__main__":
    unittest.main()
