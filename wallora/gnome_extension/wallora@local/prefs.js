import Adw from 'gi://Adw';

import { ExtensionPreferences } from 'resource:///org/gnome/Shell/Extensions/js/extensions/prefs.js';

export default class WalloraPreferences extends ExtensionPreferences {
    fillPreferencesWindow(window) {
        const page = new Adw.PreferencesPage({
            title: 'wallora',
            icon_name: 'preferences-desktop-wallpaper-symbolic',
        });
        const group = new Adw.PreferencesGroup({
            title: 'Configuration',
            description:
                'Wallpapers are managed with the wallora command. This extension only keeps the renderer window below desktop icons.',
        });
        group.add(
            new Adw.ActionRow({
                title: 'wallora status',
                subtitle: 'Show the current assignments and renderer state.',
            })
        );
        page.add(group);
        window.add(page);
    }
}
