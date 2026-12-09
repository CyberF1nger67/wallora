"""Shutdown waits for renderers to exit without holding the daemon lock."""

import threading
import unittest
from unittest import mock

from tests.test_daemon_scan_outside_lock import _probe_lock


class ShutdownLockTests(unittest.TestCase):
    def _daemon(self):
        from wallora.daemon import Daemon

        daemon = Daemon.__new__(Daemon)
        daemon.wire_services()
        daemon.lock = threading.RLock()
        daemon.stopped = threading.Event()
        daemon._server = None
        daemon.processes = {}
        daemon.specs = {}
        daemon.windows = mock.Mock()
        return daemon

    def test_lock_is_free_while_waiting_for_renderers(self):
        daemon = self._daemon()
        results = []

        def probing_wait(*_args, **_kwargs):
            _probe_lock(daemon.lock, results)

        with mock.patch.object(daemon.retirement, "_wait_retired", side_effect=probing_wait), \
             mock.patch.object(daemon, "_wait_for_renderers_gone", side_effect=probing_wait), \
             mock.patch.object(daemon, "_sweep_strays"), \
             mock.patch("wallora.daemon.paths") as paths:
            paths.pid_file.return_value.unlink.side_effect = OSError
            paths.socket_file.return_value.unlink.side_effect = OSError
            daemon.shutdown()
        self.assertEqual(results, [True, True])


if __name__ == "__main__":
    unittest.main()
