"""Control protocol between the CLI, the pickers and the daemon.

One request is one JSON object per line: ``{"cmd": <name>, <fields>...}``.  The
table below is the whole contract: which commands exist, which fields each one
takes, which are required, and which daemon method runs it.  The server checks
requests against it before anything touches the daemon, so a missing field is
reported by name instead of reaching the daemon as the string "None".

Bump PROTOCOL_VERSION when a command or field changes meaning.  Adding an
optional field or a new command does not need a bump.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .errors import WpeError

PROTOCOL_VERSION = 1


class ControlError(WpeError):
    pass


@dataclass(frozen=True)
class Field:
    name: str
    kind: str = "any"          # str (identifier) | text (free text) | bool | dict | any
    required: bool = False
    default: Any = None
    aliases: tuple[str, ...] = ()


@dataclass(frozen=True)
class Command:
    name: str
    fields: tuple[Field, ...] = ()
    # Daemon method that receives the parsed fields as keyword arguments.
    # None means the command has a custom handler in ipc.py.
    method: str | None = None
    # Commands that change state are logged, so a wallpaper that appears on its
    # own can be traced to the command that set it.  Read-only ones are not.
    changes: bool = True


DISPLAY = Field("display", "str")
REF = Field("ref", "str", required=True, aliases=("wallpaper",))

COMMANDS: dict[str, Command] = {c.name: c for c in (
    # read-only
    Command("ping", changes=False),
    Command("version", changes=False),
    Command("status", changes=False, method="status"),
    Command("displays", changes=False),
    Command("doctor", changes=False, method="doctor"),
    Command("get-global", changes=False, method="get_global_settings"),
    Command("wallpaper-settings", (Field("ref", "str", required=True),), changes=False,
            method="get_wallpaper_settings"),
    Command("list", (
        Field("type", "str"),
        Field("source", "str"),
        Field("search", "str"),
        Field("include_unsupported", "bool", default=True),
        Field("missing", "bool", default=False),
    ), changes=False),
    # changes state
    Command("apply", (DISPLAY, REF, Field("overrides", "dict")), method="apply"),
    Command("clear", (DISPLAY,), method="clear"),
    Command("delete", (REF, Field("confirm", "bool", default=False)), method="delete_wallpaper"),
    Command("pause", method="pause"),
    Command("resume", method="resume"),
    Command("set", (Field("key", "str", required=True), Field("value"), DISPLAY), method="set_setting"),
    Command("preset", (Field("preset", "str", required=True), DISPLAY), method="apply_preset"),
    Command("property", (DISPLAY, Field("key", "str", required=True), Field("value", "text", required=True)),
            method="set_property"),
    Command("set-global", (Field("values", "dict", default={}),), method="set_global_settings"),
    Command("set-language", (Field("language", "str", required=True),), method="set_language"),
    Command("set-wallpaper-settings", (REF, Field("values", "dict"), Field("reset", "bool", default=False)),
            method="set_wallpaper_settings"),
    Command("rescan", method="rescan"),
    Command("reload", method="reload"),
    Command("restart", (DISPLAY,), method="restart"),
    Command("open-downloads", method="open_downloads"),
    Command("stop"),
)}


def _identifier(command: Command, field: Field, raw: Any) -> str | None:
    """Names and refs: "" means "not given"; a required one must not be empty."""
    text = str(raw)
    if field.required and not text:
        raise ControlError(f"{command.name}: {field.name!r} must not be empty")
    return text or None


def parse_fields(command: Command, request: dict[str, Any]) -> dict[str, Any]:
    """Validate and convert one request's fields for ``command``.

    Returns {field name: value}.  Missing optional fields get their default.
    Raises ControlError naming the first missing or malformed required field.
    """
    values: dict[str, Any] = {}
    for field in command.fields:
        raw = None
        for key in (field.name, *field.aliases):
            if request.get(key) is not None:
                raw = request[key]
                break
        if raw is None:
            if field.required:
                raise ControlError(f"{command.name}: missing {field.name!r}")
            values[field.name] = field.default
            continue
        if field.kind == "str":
            value = _identifier(command, field, raw)
        elif field.kind == "text":
            value = str(raw)
        elif field.kind == "bool":
            value = bool(raw)
        elif field.kind == "dict":
            value = raw if isinstance(raw, dict) else field.default
        else:
            value = raw
        values[field.name] = value if value is not None else field.default
    return values


def command_for(name: str) -> Command:
    command = COMMANDS.get(name)
    if command is None:
        raise ControlError(f"Unknown command {name!r}")
    return command
