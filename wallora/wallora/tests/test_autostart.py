"""Stopping the daemon must stick: read-only commands must not bring it back."""

from __future__ import annotations

import unittest
from unittest import mock

from wallora import cli_client


class RequestAutoStartTests(unittest.TestCase):
    def test_status_does_not_start_stopped_daemon(self):
        with mock.patch.object(cli_client, "_running", return_value=False), \
                mock.patch.object(cli_client, "ensure_daemon") as ensure:
            with self.assertRaises(SystemExit):
                cli_client.request("status")
            ensure.assert_not_called()

    def test_apply_starts_stopped_daemon(self):
        with mock.patch.object(cli_client, "_running", side_effect=[False, True]), \
                mock.patch.object(cli_client, "ensure_daemon", return_value=True) as ensure, \
                mock.patch.object(cli_client, "send_request", return_value={"ok": True, "result": {}}):
            cli_client.request("apply", auto_start=True, display="DP-1", ref="x")
            ensure.assert_called_once()


if __name__ == "__main__":
    unittest.main()
