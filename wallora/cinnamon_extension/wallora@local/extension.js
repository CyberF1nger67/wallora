/*
 * Wallpaper Engine for Linux - Cinnamon helper.
 *
 * Cinnamon (Muffin) on Wayland does not expose window state to other
 * processes, so this extension exports org.wallora.Windows on the session
 * bus.  GetState() returns a JSON list with one entry per monitor
 * ({x, y, width, height, level}) where level is none, normal, maximized or
 * fullscreen for the normal windows on the active workspace.  The wallora
 * daemon reads it the same way it reads the GNOME Shell extension, so pause
 * and unload on fullscreen work on Cinnamon too.
 *
 * The renderer itself is an XWayland window of type DESKTOP, which Muffin
 * keeps below ordinary windows, so this extension does not move any window.
 *
 * SPDX-License-Identifier: GPL-3.0-or-later
 */

const Gio = imports.gi.Gio;
const Meta = imports.gi.Meta;
const Main = imports.ui.main;

const BUS_NAME = 'org.wallora.Windows';
const OBJECT_PATH = '/org/wallora/Windows';
const INTERFACE_XML = `
<node>
  <interface name="org.wallora.Windows">
    <method name="GetState">
      <arg type="s" direction="out" name="state"/>
    </method>
  </interface>
</node>`;
const LEVEL_RANK = {none: 0, normal: 1, maximized: 2, fullscreen: 3};

let _dbus = null;
let _nameId = 0;

function _isMaximized(window) {
    if (window.maximized_horizontally && window.maximized_vertically)
        return true;
    // Older Muffin builds only expose the combined flags.
    return typeof window.get_maximized === 'function' && window.get_maximized() === 3;
}

function _getState() {
    const monitors = Main.layoutManager.monitors.map(monitor => ({
        x: monitor.x,
        y: monitor.y,
        width: monitor.width,
        height: monitor.height,
        level: 'none',
    }));
    try {
        const workspace = global.workspace_manager.get_active_workspace();
        for (const actor of global.get_window_actors()) {
            const window = actor.meta_window;
            if (!window || window.minimized || !window.located_on_workspace(workspace))
                continue;
            if (window.get_window_type() !== Meta.WindowType.NORMAL)
                continue;
            const monitor = monitors[window.get_monitor()];
            if (!monitor)
                continue;
            let level = 'normal';
            if (window.is_fullscreen())
                level = 'fullscreen';
            else if (_isMaximized(window))
                level = 'maximized';
            if (LEVEL_RANK[level] > LEVEL_RANK[monitor.level])
                monitor.level = level;
        }
    } catch (error) {
        global.logError('wallora: cannot read window state: ' + error);
    }
    return JSON.stringify(monitors);
}

function _exportDBus() {
    try {
        const object = {GetState: _getState};
        _dbus = Gio.DBusExportedObject.wrapJSObject(INTERFACE_XML, object);
        _dbus.export(Gio.DBus.session, OBJECT_PATH);
        _nameId = Gio.bus_own_name_on_connection(
            Gio.DBus.session, BUS_NAME, Gio.BusNameOwnerFlags.NONE, null, null);
    } catch (error) {
        global.logError('wallora: cannot export the window state service: ' + error);
    }
}

function _unexportDBus() {
    try {
        if (_dbus)
            _dbus.unexport();
        if (_nameId)
            Gio.bus_unown_name(_nameId);
    } catch (error) {
        global.logError('wallora: cannot remove the window state service: ' + error);
    }
    _dbus = null;
    _nameId = 0;
}

function init(metadata) {
    // Nothing to set up before enable(); kept for Cinnamon's extension API.
}

function enable() {
    _exportDBus();
}

function disable() {
    _unexportDBus();
}
