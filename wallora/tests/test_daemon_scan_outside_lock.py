"""The slow hardware/Steam scans must not run while the daemon lock is held."""

import threading
import time
import unittest
from types import SimpleNamespace
from unittest import mock


def _probe_lock(lock, results):
    """From another thread, try to take the lock and immediately release it."""
    def run():
        got = lock.acquire(timeout=1.0)
        results.append(got)
        if got:
            lock.release()
    thread = threading.Thread(target=run)
    thread.start()
    thread.join()


class ScanOutsideLockTests(unittest.TestCase):
    def _daemon(self):
        from wallora.daemon import Daemon
        from wallora.steam import SteamState

        daemon = Daemon.__new__(Daemon)

        daemon.wire_services()
        daemon.lock = threading.RLock()
        daemon.stopped = threading.Event()
        # Far in the past, so both scans are due regardless of how long the host has been up.
        daemon._last_display_scan = -1e9
        daemon._last_steam_scan = -1e9
        daemon._last_fullscreen_check = time.monotonic()
        daemon._restart_at = {}
        daemon.processes = {}
        daemon.errors = {}
        daemon.displays = []
        daemon._display_signature = ()
        daemon.steam = SteamState()
        daemon._last_catalog_signature = None
        daemon._global_paused = False
        daemon.config = SimpleNamespace(data={}, engine={}, displays={}, assignment=lambda n: None,
                                        effective=lambda n: {}, save=mock.Mock())
        daemon.power = mock.Mock(battery_paused=False, battery_limited=False, paused=False)
        daemon.power.battery_state.return_value = (False, False)
        daemon.power.refresh.return_value = False
        daemon.windows = mock.Mock(levels={})
        daemon.windows.refresh.return_value = False
        from wallora.catalog import Catalog
        daemon.catalog = Catalog(daemon.steam)
        daemon.reconcile = mock.Mock()
        daemon._ensure_kde_icons = mock.Mock()
        daemon._settle_pauses = mock.Mock()
        return daemon

    def test_lock_is_free_while_displays_are_detected(self):
        daemon = self._daemon()
        results = []

        def fake_detect():
            _probe_lock(daemon.lock, results)
            return []

        with mock.patch("wallora.daemon.displays_mod.detect", side_effect=fake_detect), \
             mock.patch("wallora.daemon.steam_mod.discover", return_value=daemon.steam):
            daemon.tick()
        self.assertEqual(results, [True])

    def test_lock_is_free_while_steam_is_discovered(self):
        daemon = self._daemon()
        results = []

        def fake_discover():
            _probe_lock(daemon.lock, results)
            return daemon.steam

        with mock.patch("wallora.daemon.displays_mod.detect", return_value=[]), \
             mock.patch("wallora.daemon.steam_mod.discover", side_effect=fake_discover):
            daemon.tick()
        self.assertEqual(results, [True])

    def test_prefetched_scan_is_applied_without_rescanning(self):
        daemon = self._daemon()
        fresh = [SimpleNamespace(name="DP-1", x=0, y=0, width=1920, height=1080, scale=1.0, primary=True)]
        with mock.patch("wallora.daemon.displays_mod.detect", return_value=fresh) as detect, \
             mock.patch("wallora.daemon.steam_mod.discover", return_value=daemon.steam):
            daemon.tick()
        self.assertEqual(detect.call_count, 1)
        self.assertIs(daemon.displays, fresh)


class RetireInBackgroundTests(unittest.TestCase):
    def test_slow_stop_does_not_block_reconcile(self):
        from wallora.daemon import Daemon
        daemon = ScanOutsideLockTests()._daemon()
        stopped = threading.Event()

        class SlowProcess:
            alive = True
            restarts = 0
            def stop(self):
                time.sleep(1.0)
                stopped.set()

        daemon.processes = {"DP-1": SlowProcess()}
        daemon.displays = []  # DP-1 disappeared: its renderer must be retired
        daemon.specs = {}
        started = time.monotonic()
        # The fixture replaces reconcile with a Mock; call the real method.
        Daemon.reconcile(daemon, "test")
        elapsed = time.monotonic() - started
        self.assertLess(elapsed, 0.5, "reconcile waited for the renderer to stop")
        self.assertTrue(stopped.wait(3.0), "the renderer was never stopped")
        self.assertIsInstance(daemon, Daemon)

    def test_catalog_swap_leaves_previous_catalog_untouched(self):
        from wallora.catalog import Catalog
        from wallora.steam import SteamState
        daemon = ScanOutsideLockTests()._daemon()
        old = daemon.catalog
        old_known = old._known
        shadow = daemon.scanner._shadow_catalog(SteamState())
        self.assertIsNot(shadow, old)
        self.assertIs(old._known, old_known)
        self.assertIsInstance(shadow, Catalog)


if __name__ == "__main__":
    unittest.main()
