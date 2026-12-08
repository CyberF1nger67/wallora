"""Only one daemon may own the renderers at a time."""

from __future__ import annotations

import fcntl
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from wpe_linux import instance, paths


def _fake_daemon(directory: Path, seconds: int = 300) -> subprocess.Popen:
    """A process that looks exactly like `wpe-linux daemon` to the scanner."""
    script = directory / "wpe-linux"
    script.write_text(f"#!{sys.executable}\nimport time\ntime.sleep({seconds})\n", encoding="utf-8")
    script.chmod(0o755)
    proc = subprocess.Popen([str(script), "daemon", "--foreground"])
    # Wait until the child has exec'd the script; before that /proc shows the
    # parent's command line and the scanner correctly does not see a daemon.
    deadline = time.monotonic() + 5
    while not instance._is_wpe_daemon(proc.pid) and time.monotonic() < deadline:
        time.sleep(0.02)
    return proc


class SingleInstanceTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.runtime = Path(self._tmp.name)
        self.env = mock.patch.dict(os.environ, {
            "XDG_RUNTIME_DIR": str(self.runtime),
            "WPE_PIDFILE": str(self.runtime / "wpe-linux" / "daemon.pid"),
        })
        self.env.start()
        instance._lock_handle = None

    def tearDown(self):
        if instance._lock_handle is not None:
            instance._lock_handle.close()
            instance._lock_handle = None
        self.env.stop()
        self._tmp.cleanup()

    def test_second_acquire_is_refused(self):
        self.assertTrue(instance.acquire())
        holder = open(paths.runtime_dir() / "daemon.lock", "a+")
        try:
            with self.assertRaises(OSError):
                fcntl.flock(holder.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        finally:
            holder.close()

    def test_lock_released_when_holder_exits(self):
        script = (
            "import fcntl, sys, time\n"
            "h = open(sys.argv[1], 'a+')\n"
            "fcntl.flock(h.fileno(), fcntl.LOCK_EX)\n"
            "print('locked', flush=True)\n"
            "time.sleep(300)\n"
        )
        paths.ensure_runtime_dirs()
        lock_path = str(paths.runtime_dir() / "daemon.lock")
        child = subprocess.Popen([sys.executable, "-c", script, lock_path], stdout=subprocess.PIPE, text=True)
        try:
            self.assertEqual(child.stdout.readline().strip(), "locked")
            self.assertFalse(instance.acquire())
        finally:
            child.kill()
            child.wait()
            child.stdout.close()
        self.assertTrue(instance.acquire())

    def test_previous_daemon_is_retired(self):
        paths.ensure_runtime_dirs()
        old = _fake_daemon(Path(tempfile.mkdtemp()))
        try:
            paths.pid_file().write_text(f"{old.pid}\n")
            self.assertTrue(instance.acquire())
            deadline = time.monotonic() + 5
            while old.poll() is None and time.monotonic() < deadline:
                time.sleep(0.05)
            self.assertIsNotNone(old.poll(), "old daemon must be stopped")
        finally:
            if old.poll() is None:
                old.kill()
                old.wait()

    def test_unrelated_pid_is_not_killed(self):
        paths.ensure_runtime_dirs()
        other = subprocess.Popen(["sleep", "300"])
        try:
            paths.pid_file().write_text(f"{other.pid}\n")
            self.assertTrue(instance.acquire())
            time.sleep(0.2)
            self.assertIsNone(other.poll())
        finally:
            other.kill()
            other.wait()


if __name__ == "__main__":
    unittest.main()


class OrphanDaemonTests(unittest.TestCase):
    """An old daemon with no pid file must still be stopped."""

    def test_orphan_daemon_without_pid_file_is_retired(self):
        from unittest import mock as _mock
        orphan = _fake_daemon(Path(tempfile.mkdtemp()))
        try:
            with _mock.patch.dict(os.environ, {"XDG_RUNTIME_DIR": tempfile.mkdtemp()}, clear=False):
                paths.ensure_runtime_dirs()
                instance._lock_handle = None
                self.assertTrue(instance.acquire())
                deadline = time.monotonic() + 5
                while orphan.poll() is None and time.monotonic() < deadline:
                    time.sleep(0.05)
                self.assertIsNotNone(orphan.poll(), "orphan daemon must be stopped")
        finally:
            if orphan.poll() is None:
                orphan.kill()
                orphan.wait()
            if instance._lock_handle is not None:
                instance._lock_handle.close()
                instance._lock_handle = None


class ShellIsNotDaemonTests(unittest.TestCase):
    def test_shell_mentioning_daemon_is_not_matched(self):
        shell = subprocess.Popen(["sh", "-c", "sleep 300  # wpe-linux daemon --foreground"])
        try:
            time.sleep(0.2)
            self.assertFalse(instance._is_wpe_daemon(shell.pid))
        finally:
            shell.kill()
            shell.wait()
