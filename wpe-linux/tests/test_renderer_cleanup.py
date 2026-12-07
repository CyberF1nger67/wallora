"""Renderer processes must never outlive their wallpaper or duplicate it."""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

from wpe_linux import engine


def _alive(pid: int) -> bool:
    try:
        with open(f"/proc/{pid}/stat", encoding="utf-8") as handle:
            state = handle.read().rsplit(")", 1)[1].split()[0]
    except (OSError, IndexError):
        return False
    return state not in {"Z", "X"}


def _wait_pid(path: Path, timeout: float = 5.0) -> int:
    """Wait until the shell has written a complete PID into *path*."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            text = path.read_text().strip()
        except OSError:
            text = ""
        if text.isdigit():
            return int(text)
        time.sleep(0.02)
    raise AssertionError(f"no PID written to {path}")


def _wait_dead(pid: int, timeout: float = 3.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not _alive(pid):
            return True
        time.sleep(0.05)
    return not _alive(pid)


class StopTests(unittest.TestCase):
    def test_stop_kills_children_when_leader_already_exited(self):
        with tempfile.TemporaryDirectory() as tmp:
            pidfile = Path(tmp) / "child.pid"
            spec = SimpleNamespace(
                command=["sh", "-c", f"sleep 300 & echo $! > {pidfile}; exit 0"],
                env=dict(os.environ),
                log_path=Path(tmp) / "r.log",
                helper_command=None,
                nice=0,
                preview=lambda: "test",
            )
            proc = engine.EngineProcess(spec)
            proc.start()
            child = _wait_pid(pidfile)
            # Let the leader exit and reap it, as Daemon.tick() does via poll().
            time.sleep(0.3)
            self.assertIsNotNone(proc.poll())
            self.assertTrue(_alive(child), "child should still be running after leader exit")

            proc.stop()
            self.assertTrue(_wait_dead(child), "stop() must kill the orphaned child")

    def test_pause_and_resume_act_on_whole_group(self):
        with tempfile.TemporaryDirectory() as tmp:
            pidfile = Path(tmp) / "child.pid"
            spec = SimpleNamespace(
                command=["sh", "-c", f"sleep 300 & echo $! > {pidfile}; sleep 300"],
                env=dict(os.environ),
                log_path=Path(tmp) / "r.log",
                helper_command=None,
                nice=0,
                preview=lambda: "test",
            )
            proc = engine.EngineProcess(spec)
            proc.start()
            try:
                child = _wait_pid(pidfile)
                proc.pause()
                deadline = time.monotonic() + 3
                state = ""
                while time.monotonic() < deadline:
                    with open(f"/proc/{child}/stat", encoding="utf-8") as handle:
                        state = handle.read().rsplit(")", 1)[1].split()[0]
                    if state == "T":
                        break
                    time.sleep(0.05)
                self.assertEqual(state, "T", "child must be stopped together with the leader")
                proc.resume()
            finally:
                proc.stop()


class DescendantTests(unittest.TestCase):
    def test_child_of_renderer_in_own_session_is_not_a_stray(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            renderer = directory / "renderer"
            shutil.copy("/bin/sh", renderer)
            renderer.chmod(0o755)
            # The renderer starts a child of its own binary in a new session.
            script = f"setsid {renderer} -c 'sleep 300' & sleep 300"
            spec = SimpleNamespace(command=[str(renderer), "-c", script], env=dict(os.environ),
                                   log_path=directory / "r.log", helper_command=None, nice=0,
                                   preview=lambda: "x")
            proc = engine.EngineProcess(spec)
            proc.start()
            try:
                time.sleep(0.5)
                roots = proc.owned_groups
                keep = engine.descendant_groups(roots) | roots
                killed = engine.kill_stray_renderers(renderer, keep=keep)
                self.assertEqual(killed, [], "a child of a tracked renderer must not be killed")
            finally:
                proc.stop()


class StrayTests(unittest.TestCase):
    def _fake_renderer(self, directory: Path) -> Path:
        target = directory / "renderer"
        shutil.copy("/bin/sleep", target)
        target.chmod(0o755)
        return target

    def test_kill_stray_renderers_terminates_untracked_group(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            binary = self._fake_renderer(directory)
            stray = subprocess.Popen([str(binary), "300"], start_new_session=True)
            try:
                time.sleep(0.2)
                killed = engine.kill_stray_renderers(binary, keep=set())
                self.assertIn(stray.pid, killed)
                self.assertIsNotNone(stray.wait(timeout=3))
            finally:
                if stray.poll() is None:
                    stray.kill()

    def test_kill_stray_renderers_keeps_tracked_group(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            binary = self._fake_renderer(directory)
            tracked = subprocess.Popen([str(binary), "300"], start_new_session=True)
            try:
                time.sleep(0.2)
                killed = engine.kill_stray_renderers(binary, keep={tracked.pid})
                self.assertEqual(killed, [])
                self.assertIsNone(tracked.poll())
            finally:
                tracked.kill()
                tracked.wait()

    def test_other_programs_in_same_folder_are_untouched(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            self._fake_renderer(directory)
            other = subprocess.Popen(["sleep", "300"], start_new_session=True)
            try:
                time.sleep(0.2)
                killed = engine.kill_stray_renderers(directory / "renderer", keep=set())
                self.assertEqual(killed, [])
                self.assertIsNone(other.poll())
            finally:
                other.kill()
                other.wait()


if __name__ == "__main__":
    unittest.main()
