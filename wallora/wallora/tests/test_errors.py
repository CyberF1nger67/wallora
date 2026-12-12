"""Error hierarchy and the logging rules at the boundaries."""

import io
import json
import unittest
from types import SimpleNamespace
from unittest import mock

from wallora import ipc, workshop_store
from wallora.catalog import CatalogError
from wallora.engine import EngineError
from wallora.errors import WpeError
from wallora.protocol import ControlError
from wallora.workshop_store import StoreError


class HierarchyTests(unittest.TestCase):
    def test_expected_errors_share_the_base(self):
        for cls in (EngineError, CatalogError, ControlError, StoreError):
            self.assertTrue(issubclass(cls, WpeError), cls.__name__)

    def test_base_keeps_runtime_error_compatibility(self):
        # Code that catches RuntimeError (as before) still catches these.
        self.assertTrue(issubclass(WpeError, RuntimeError))
        self.assertTrue(issubclass(ControlError, RuntimeError))


def _handle(line: bytes, dispatch):
    handler = ipc._Handler.__new__(ipc._Handler)
    handler.rfile = io.BytesIO(line)
    handler.wfile = io.BytesIO()
    handler.server = SimpleNamespace(dispatch=dispatch)
    handler.handle()
    return json.loads(handler.wfile.getvalue().decode("utf-8"))


class SocketHandlerLoggingTests(unittest.TestCase):
    def test_expected_error_is_returned_and_logged_at_debug(self):
        def dispatch(request):
            raise ControlError("set: missing 'key'")

        with self.assertLogs("wallora.ipc", level="DEBUG") as logs:
            response = _handle(b'{"cmd": "set"}\n', dispatch)
        self.assertFalse(response["ok"])
        self.assertEqual(response["error"], "set: missing 'key'")
        self.assertEqual(response["error_type"], "ControlError")
        self.assertTrue(all(record.levelname != "ERROR" for record in logs.records))

    def test_bad_json_is_an_expected_refusal(self):
        response = _handle(b"not json\n", lambda request: {"ok": True})
        self.assertFalse(response["ok"])

    def test_unexpected_error_is_logged_with_traceback(self):
        def dispatch(request):
            raise KeyError("bug")

        with self.assertLogs("wallora.ipc", level="ERROR") as logs:
            response = _handle(b'{"cmd": "status"}\n', dispatch)
        self.assertFalse(response["ok"])
        self.assertEqual(response["error_type"], "KeyError")
        self.assertIsNotNone(logs.records[0].exc_info)


class StoreInstalledLoggingTests(unittest.TestCase):
    def test_failure_is_logged_and_gives_empty_set(self):
        with mock.patch("wallora.steam.discover", side_effect=OSError("unreadable")), \
             self.assertLogs("wallora.store", level="DEBUG") as logs:
            self.assertEqual(workshop_store.installed_item_ids(), set())
        self.assertIn("Cannot read installed Steam items", logs.output[0])


if __name__ == "__main__":
    unittest.main()
