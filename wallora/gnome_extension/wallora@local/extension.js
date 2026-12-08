/*
 * Wallpaper Engine for Linux - GNOME Shell helper.
 *
 * The renderer runs under XWayland and wpe-x11-helper marks its window as
 * _NET_WM_WINDOW_TYPE_DESKTOP with an empty input shape.  Mutter already
 * keeps DESKTOP windows below normal windows, but Desktop Icons NG (DING)
 * also uses a desktop window.  This extension makes sure the wallpaper stays
 * below the icon window and on every workspace.
 *
 * It deliberately does not listen to "restacked": lowering a window emits a
 * restack, so reacting to that signal would create an endless loop.  Mutter
 * maintains the desktop layer by itself after the initial lower().
 *
 * It also exports org.wpe_linux.Windows on the session bus.  GetState()
 * returns a JSON list with one entry per monitor ({x, y, width, height,
 * level}) where level is none, normal, maximized or fullscreen for the
 * windows on the active workspace.  The wpe-linux daemon uses it to pause the
 * wallpaper while another window is open.
 *
 * SPDX-License-Identifier: GPL-3.0-or-later
 */

import Gio from 'gi://Gio';
import Meta from 'gi://Meta';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import { Extension } from 'resource:///org/gnome/shell/extensions/extension.js';

const WINDOW_TITLE_PREFIX = 'wpe-linux';
const WM_CLASS_HINTS = ['wallpaperengine', 'wpe-linux', 'linux-wallpaperengine'];
const BUS_NAME = 'org.wpe_linux.Windows';
const OBJECT_PATH = '/org/wpe_linux/Windows';
const INTERFACE_XML = `
<node>
  <interface name="org.wpe_linux.Windows">
    <method name="GetState">
      <arg type="s" direction="out" name="state"/>
    </method>
  </interface>
</node>`;
const LEVEL_RANK = {none: 0, normal: 1, maximized: 2, fullscreen: 3};

export default class WpeLinuxExtension extends Extension {
    enable() {
        this._display = global.display;
        this._handled = new Set();
        this._handler = this._display.connect('window-created', (_display, window) => {
            this._apply(window);
        });
        for (const actor of global.get_window_actors())
            this._apply(actor.meta_window);
        this._exportDBus();
    }

    disable() {
        this._unexportDBus();
        if (this._handler) {
            this._display.disconnect(this._handler);
            this._handler = 0;
        }
        this._handled?.clear();
        this._handled = null;
        this._display = null;
    }

    _exportDBus() {
        try {
            this._dbus = Gio.DBusExportedObject.wrapJSObject(INTERFACE_XML, this);
            this._dbus.export(Gio.DBus.session, OBJECT_PATH);
            this._nameId = Gio.bus_own_name_on_connection(
                Gio.DBus.session, BUS_NAME, Gio.BusNameOwnerFlags.NONE, null, null);
        } catch (error) {
            logError(error, 'wpe-linux: cannot export the window state service');
        }
    }

    _unexportDBus() {
        try {
            this._dbus?.unexport();
            if (this._nameId)
                Gio.bus_unown_name(this._nameId);
        } catch (error) {
            logError(error, 'wpe-linux: cannot remove the window state service');
        }
        this._dbus = null;
        this._nameId = 0;
    }

    GetState() {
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
                if (this._isWallpaperWindow(window))
                    continue;
                const monitor = monitors[window.get_monitor()];
                if (!monitor)
                    continue;
                let level = 'normal';
                if (window.is_fullscreen())
                    level = 'fullscreen';
                else if (window.maximized_horizontally && window.maximized_vertically)
                    level = 'maximized';
                if (LEVEL_RANK[level] > LEVEL_RANK[monitor.level])
                    monitor.level = level;
            }
        } catch (error) {
            logError(error, 'wpe-linux: cannot read window state');
        }
        return JSON.stringify(monitors);
    }

    _apply(window) {
        if (!window || this._handled?.has(window))
            return;
        if (!this._isWallpaperWindow(window))
            return;
        this._handled.add(window);
        try {
            if (!window.is_on_all_workspaces())
                window.stick();
            window.lower();
        } catch (error) {
            logError(error, 'wpe-linux: cannot lower wallpaper window');
        }
    }

    _isWallpaperWindow(window) {
        if (!window)
            return false;
        try {
            if (window.get_window_type() !== Meta.WindowType.DESKTOP)
                return false;
            const title = (window.get_title() || '').toLowerCase();
            if (title.startsWith(WINDOW_TITLE_PREFIX))
                return true;
            const wmClass = (window.get_wm_class() || '').toLowerCase();
            return WM_CLASS_HINTS.some(hint => wmClass.includes(hint));
        } catch (error) {
            return false;
        }
    }
}
