"""The control protocol table matches the clients and the daemon."""

import re
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from wallora import ipc
from wallora.daemon import Daemon
from wallora.protocol import COMMANDS, PROTOCOL_VERSION, ControlError, command_for, parse_fields

SRC = Path(__file__).resolve().parents[1] / "src" / "wallora"


class ContractTests(unittest.TestCase):
    def test_every_command_a_client_sends_is_in_the_table(self):
        sent = set()
        for path in SRC.glob("*.py"):
            text = path.read_text(encoding="utf-8")
            sent.update(re.findall(r'(?<![\w-])request\(\s*"([a-z-]+)"', text))
            sent.update(re.findall(r'_request\(\s*"([a-z-]+)"', text))
        self.assertTrue(sent, "expected to find client commands in the sources")
        self.assertEqual(sent - set(COMMANDS), set())

    def test_every_daemon_method_in_the_table_exists(self):
        daemon = Daemon.__new__(Daemon)
        daemon.wire_services()
        for command in COMMANDS.values():
            if command.method is not None:
                self.assertTrue(callable(daemon.command(command.method)), command.name)

    def test_every_command_has_a_handler(self):
        for command in COMMANDS.values():
            has_custom = command.name in ipc._CUSTOM
            self.assertTrue(has_custom or command.method is not None, command.name)


class ParseTests(unittest.TestCase):
    def test_missing_required_field_is_named(self):
        with self.assertRaisesRegex(ControlError, "set: missing 'key'"):
            parse_fields(COMMANDS["set"], {"cmd": "set"})

    def test_empty_identifier_is_rejected_when_required(self):
        with self.assertRaisesRegex(ControlError, "must not be empty"):
            parse_fields(COMMANDS["wallpaper-settings"], {"cmd": "wallpaper-settings", "ref": ""})

    def test_empty_free_text_is_kept(self):
        values = parse_fields(COMMANDS["property"], {"cmd": "property", "display": "DP-1", "key": "k", "value": ""})
        self.assertEqual(values["value"], "")

    def test_alias_wallpaper_fills_ref(self):
        values = parse_fields(COMMANDS["apply"], {"cmd": "apply", "display": "DP-1", "wallpaper": "workshop:2"})
        self.assertEqual(values["ref"], "workshop:2")

    def test_optional_empty_string_becomes_none(self):
        values = parse_fields(COMMANDS["list"], {"cmd": "list", "type": ""})
        self.assertIsNone(values["type"])
        self.assertTrue(values["include_unsupported"])

    def test_malformed_dict_falls_back_to_default(self):
        values = parse_fields(COMMANDS["set-global"], {"cmd": "set-global", "values": "not a dict"})
        self.assertEqual(values["values"], {})

    def test_unknown_command(self):
        with self.assertRaisesRegex(ControlError, "Unknown command 'nope'"):
            command_for("nope")


class ServerTests(unittest.TestCase):
    def setUp(self):
        self.server = ipc.ControlServer(SimpleNamespace(), Path("/nonexistent/socket"))

    def test_ping_reports_protocol_version(self):
        with mock.patch("wallora.ipc.os.getpid", return_value=1):
            response = self.server.dispatch({"cmd": "ping"})
        self.assertEqual(response["protocol"], PROTOCOL_VERSION)
        self.assertEqual(response["cmd"], "ping")

    def test_missing_field_is_an_error_before_the_daemon_is_called(self):
        setter = mock.Mock()
        daemon = SimpleNamespace(command=lambda name: setter)
        server = ipc.ControlServer(daemon, Path("/nonexistent/socket"))
        with self.assertRaisesRegex(ControlError, "missing 'key'"):
            server.dispatch({"cmd": "set", "value": 1})
        setter.assert_not_called()

    def test_read_only_commands_are_not_logged(self):
        for name in ("ping", "version", "status", "displays", "doctor", "get-global"):
            self.assertFalse(COMMANDS[name].changes, name)
        self.assertTrue(COMMANDS["apply"].changes)


if __name__ == "__main__":
    unittest.main()
