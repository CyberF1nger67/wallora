"""Publish KWin's active window state to the daemon.

KWin does not expose a non-interactive "active window" getter on D-Bus:
``queryWindowInfo`` opens an interactive picker, which is unusable for
polling.  A KWin script, on the other hand, can read ``workspace`` directly.
KWin scripts cannot write files, but they can call D-Bus methods with
``callDBus``.

This module therefore runs a tiny D-Bus service in the daemon and loads a
small persistent KWin script.  The script reports the active window (and
whether any normal window is open) whenever the window state changes.  The
daemon writes the report to the same ``foreground.json`` snapshot that the
GNOME extension uses, so :mod:`wallora.foreground` does not need a special
code path.

Everything is optional: if PyGObject/dbus-python is missing, KWin scripting
is unavailable, or the user is not on Plasma, :meth:`KWinBridge.start`
returns ``False`` and detection falls back to ``kdotool``/``xprop`` or a
user-provided command.
"""

from __future__ import annotations

import json
import logging
import shutil
import subprocess
import threading
import time
from pathlib import Path

from . import foreground, paths

LOG = logging.getLogger("wallora.kwin")

SERVICE_NAME = "org.wallora.Linux"
OBJECT_PATH = "/Foreground"
INTERFACE = "org.wallora.Linux.Foreground"
SCRIPT_NAME = "wallora-foreground"

_SCRIPT = r"""
// Per-monitor state for the daemon: the most visible window on each output.
// fullscreen > maximized > normal; windows on other virtual desktops and our
// own wallpaper windows do not count.
var WPE_RANK = { none: 0, normal: 1, maximized: 2, fullscreen: 3 };

function wpeIsOurs(w) {
    var klass = String(w.resourceClass || "").toLowerCase();
    return klass.indexOf("wallpaperengine") >= 0 || klass.indexOf("wallora") >= 0;
}

function wpeOnThisDesktop(w) {
    // Missing properties on some KWin builds count as visible, so a window is never hidden by accident.
    if (w.onAllDesktops === true) return true;
    return w.onCurrentDesktop !== false;
}

function wpeLevel(w) {
    if (w.fullScreen) return "fullscreen";
    if (w.maximized || (w.maximizedHorizontally && w.maximizedVertically)) return "maximized";
    return "normal";
}

function wpeOutputName(w) {
    try {
        if (w.output && w.output.name) return String(w.output.name);
    } catch (e) {}
    return "";
}

function wpeSnapshot() {
    var active = false;
    var appId = "";
    var title = "";
    var pid = null;
    try {
        var w = workspace.activeWindow;
        if (w) {
            appId = w.resourceClass || "";
            title = w.caption || "";
            pid = w.pid || null;
            active = w.normalWindow && !w.minimized;
        }
    } catch (e) {}

    var anyWindow = false;
    var outputs = {};
    try {
        var windows = workspace.stackingOrder;
        for (var i = 0; i < windows.length; i++) {
            var candidate = windows[i];
            if (!candidate.normalWindow || candidate.minimized) continue;
            if (wpeIsOurs(candidate)) continue;
            anyWindow = true;
            if (!wpeOnThisDesktop(candidate)) continue;
            var name = wpeOutputName(candidate);
            if (!name) continue;
            var level = wpeLevel(candidate);
            if (WPE_RANK[level] > (WPE_RANK[outputs[name]] || 0)) outputs[name] = level;
        }
    } catch (e) {}

    var payload = {
        active: active,
        any_window: anyWindow,
        outputs: outputs,
        app_id: String(appId || ""),
        title: String(title || ""),
        pid: (pid === null || pid === undefined) ? null : Number(pid),
        updated: Date.now() / 1000,
        source: "kwin"
    };
    try {
        callDBus("org.wallora.Linux", "/Foreground", "org.wallora.Linux.Foreground",
                 "Report", JSON.stringify(payload));
    } catch (e) {}
}

function wpeWatch(win) {
    // Each signal is optional across KWin versions; a missing one must not stop the others.
    var signals = ["minimizedChanged", "fullScreenChanged", "maximizedChanged",
                   "outputChanged", "desktopsChanged", "onAllDesktopsChanged"];
    for (var i = 0; i < signals.length; i++) {
        try { win[signals[i]].connect(wpeSnapshot); } catch (e) {}
    }
}

wpeSnapshot();
try { workspace.windowActivated.connect(wpeSnapshot); } catch (e) {}
try {
    workspace.windowAdded.connect(function (win) {
        wpeWatch(win);
        wpeSnapshot();
    });
} catch (e) {}
try { workspace.windowRemoved.connect(wpeSnapshot); } catch (e) {}
try {
    var existing = workspace.stackingOrder;
    for (var j = 0; j < existing.length; j++)
        wpeWatch(existing[j]);
} catch (e) {}
"""

try:  # pragma: no cover - availability depends on the host distribution
    import dbus
    import dbus.mainloop.glib
    import dbus.service
    from gi.repository import GLib

    _DBUS_AVAILABLE = True
except ImportError:  # optional dependency: dbus-python or PyGObject is missing
    _DBUS_AVAILABLE = False


if _DBUS_AVAILABLE:  # pragma: no cover - exercised only in a Plasma session

    class _Reporter(dbus.service.Object):
        @dbus.service.method(INTERFACE, in_signature="s", out_signature="")
        def Report(self, payload: str) -> None:
            try:
                data = json.loads(payload)
            except ValueError:
                return
            if not isinstance(data, dict):
                return
            data["source"] = "kwin"
            foreground.write_state(data)


def script_path() -> Path:
    return paths.runtime_dir() / "kwin-foreground.js"


WINDOW_LEVELS = ("none", "normal", "maximized", "fullscreen")


def levels_from_snapshot(snapshot: dict | None, names) -> dict[str, str]:
    """Per-monitor levels from the KWin report: {display name: none|normal|maximized|fullscreen}.

    A missing or unreadable snapshot means no windows, not an unknown state:
    the bridge only reports while it runs, and the caller checks that first.
    """
    levels = {name: "none" for name in names}
    outputs = snapshot.get("outputs") if isinstance(snapshot, dict) else None
    if not isinstance(outputs, dict):
        return levels
    for name in names:
        value = str(outputs.get(name) or "none")
        if value in WINDOW_LEVELS:
            levels[name] = value
    return levels


def window_levels(names) -> dict[str, str] | None:
    """Levels from the last snapshot on disk, or None when no snapshot exists yet."""
    snapshot = foreground.read_raw_state()
    if snapshot is None or snapshot.get("source") != "kwin":
        return None
    return levels_from_snapshot(snapshot, names)


def _busctl(*arguments: str) -> subprocess.CompletedProcess | None:
    try:
        return subprocess.run(
            ["busctl", "--user", *arguments],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None


def _unload_script() -> None:
    _busctl(
        "call",
        "org.kde.KWin",
        "/Scripting",
        "org.kde.kwin.Scripting",
        "unloadScript",
        "s",
        SCRIPT_NAME,
    )


def _script_loaded() -> bool | None:
    """Whether KWin still runs our script. None if KWin could not be asked."""
    result = _busctl(
        "call",
        "org.kde.KWin",
        "/Scripting",
        "org.kde.kwin.Scripting",
        "isScriptLoaded",
        "s",
        SCRIPT_NAME,
    )
    if result is None or result.returncode != 0:
        return None
    parts = result.stdout.split()
    if len(parts) != 2 or parts[0] != "b":
        return None
    return parts[1] == "true"


# How often the daemon asks KWin whether the script is still loaded.
LIVENESS_SECONDS = 10.0


def _script_id(output: str) -> int | None:
    parts = output.split()
    if len(parts) != 2 or parts[0] != "i":
        return None
    try:
        return int(parts[1])
    except ValueError:
        return None


def _load_script(path: Path) -> int | None:
    result = _busctl(
        "call",
        "org.kde.KWin",
        "/Scripting",
        "org.kde.kwin.Scripting",
        "loadScript",
        "ss",
        str(path),
        SCRIPT_NAME,
    )
    script_id = _script_id(result.stdout) if result and result.returncode == 0 else None
    if script_id is not None and script_id >= 0:
        return script_id
    # A script with this name can survive a daemon crash.  Replace it.
    _unload_script()
    result = _busctl(
        "call",
        "org.kde.KWin",
        "/Scripting",
        "org.kde.kwin.Scripting",
        "loadScript",
        "ss",
        str(path),
        SCRIPT_NAME,
    )
    script_id = _script_id(result.stdout) if result and result.returncode == 0 else None
    return script_id if script_id is not None and script_id >= 0 else None


def _run_script(script_id: int) -> bool:
    result = _busctl(
        "call",
        "org.kde.KWin",
        f"/Scripting/Script{script_id}",
        "org.kde.kwin.Script",
        "run",
    )
    return result is not None and result.returncode == 0


class KWinBridge:
    def __init__(self) -> None:
        self._thread: threading.Thread | None = None
        self._loop = None
        self._name = None
        self._ready = threading.Event()
        self._error: str = ""
        self._script_id: int | None = None
        self._checked_at = float("-inf")

    @property
    def running(self) -> bool:
        return self._script_id is not None

    def check_alive(self) -> None:
        """Notice when KWin dropped our script (KWin restarted, or it was unloaded) and load it again.

        Until then the snapshot on disk is from before the drop, and it may say a window is
        fullscreen that has been closed since.  While the script is missing, ``running`` is
        False, so that old snapshot is no longer used and the monitor's wallpaper comes back.
        """
        if self._thread is None or not self._thread.is_alive():
            return
        now = time.monotonic()
        if now - self._checked_at < LIVENESS_SECONDS:
            return
        self._checked_at = now
        if self._script_id is not None:
            if _script_loaded() is not False:  # True, or KWin not answering: keep the current state
                return
            LOG.warning("KWin dropped the foreground script; loading it again")
            self._script_id = None
            foreground.clear_state("kwin")
        path = script_path()
        script_id = _load_script(path) if path.exists() else None
        if script_id is not None and _run_script(script_id):
            self._script_id = script_id
            LOG.info("KWin foreground script loaded again (script %s)", script_id)

    @staticmethod
    def available() -> bool:
        return (
            _DBUS_AVAILABLE
            and foreground._kwin_desktop()
            and shutil.which("busctl") is not None
        )

    def _serve(self) -> None:  # pragma: no cover - needs a session bus
        try:
            dbus.mainloop.glib.DBusGMainLoop(set_as_default=True)
            bus = dbus.SessionBus()
            name = dbus.service.BusName(SERVICE_NAME, bus=bus, do_not_queue=True)
            _Reporter(bus, OBJECT_PATH)
            loop = GLib.MainLoop()
            self._name = name
            self._loop = loop
        except Exception as exc:  # any failure must still set _ready, or start() waits and gives up
            self._error = str(exc)
            self._ready.set()
            return
        self._ready.set()
        loop.run()

    def start(self) -> bool:
        if not self.available():
            return False
        path = script_path()
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(_SCRIPT, encoding="utf-8")
        except OSError:
            return False
        # Never let a snapshot from a crashed daemon look current.
        foreground.clear_state("kwin")
        self._thread = threading.Thread(
            target=self._serve, name="wallora-kwin-bridge", daemon=True
        )
        self._thread.start()
        if not self._ready.wait(timeout=3.0):
            self._error = "timed out while starting the D-Bus reporter"
            self.stop()
            return False
        if self._error:
            LOG.warning("KWin foreground bridge unavailable: %s", self._error)
            self.stop()
            return False
        self._script_id = _load_script(path)
        if self._script_id is None:
            LOG.warning("Could not load the KWin foreground script")
            self.stop()
            return False
        if not _run_script(self._script_id):
            LOG.warning("Could not run the KWin foreground script")
            self.stop()
            return False
        LOG.info("KWin foreground bridge started (script %s)", self._script_id)
        return True

    def stop(self) -> None:
        started = self._script_id is not None
        if self._script_id is not None:
            _unload_script()
            self._script_id = None
        loop = self._loop
        if loop is not None:
            try:
                loop.quit()
            except Exception:  # noqa: BLE001 - shutting down; never fail the stop
                LOG.debug("Could not quit the KWin bridge loop", exc_info=True)
        thread = self._thread
        if thread is not None and thread.is_alive():
            thread.join(timeout=3)
        self._thread = None
        self._loop = None
        name = self._name
        if name is not None:
            try:
                name.release()
            except Exception:  # noqa: BLE001 - shutting down; never fail the stop
                LOG.debug("Could not release the KWin bus name", exc_info=True)
            self._name = None
        foreground.clear_state("kwin")
        try:
            script_path().unlink()
        except OSError:
            pass
        if started:
            LOG.info("KWin foreground bridge stopped")
