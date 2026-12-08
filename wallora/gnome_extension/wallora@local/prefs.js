import Adw from 'gi://Adw';

import { ExtensionPreferences } from 'resource:///org/gnome/Shell/Extensions/js/extensions/prefs.js';

export default class WpeLinuxPreferences extends ExtensionPreferences {
    fillPreferencesWindow(window) {
        const page = new Adw.PreferencesPage({
            title: 'Wallpaper Engine for Linux',
            icon_name: 'preferences-desktop-wallpaper-symbolic',
        });
        const group = new Adw.PreferencesGroup({
            title: 'Configuration',
            description:
                'Wallpapers are managed with the wpe-linux command. This extension only keeps the renderer window below desktop icons.',
        });
        group.add(
            new Adw.ActionRow({
                title: 'wpe-linux status',
                subtitle: 'Show the current assignments and renderer state.',
            })
        );
        page.add(group);
        window.add(page);
    }
}
