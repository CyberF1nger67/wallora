"""Steam Web API key box and its window."""

from __future__ import annotations

from typing import Callable

from . import theme
from . import workshop_store as store
from .gtk_common import Gio, GLib, Gtk, make_button, muted_label, run_background_checked
from .gtk_frame import _dialog_window
from .i18n import tr


def _open_url(url: str) -> None:
    try:
        Gio.AppInfo.launch_default_for_uri(url, None)
    except GLib.Error:  # no link handler: the user will copy the address manually
        pass


class SteamKeyBox(Gtk.Box):
    """Steam Web API key field and buttons: save, check, delete.

    The key is typed into a masked field (PasswordEntry), so it cannot be read off the screen.
    on_changed is called after the key is saved or deleted.
    """

    def __init__(self, on_changed: Callable[[], None] | None = None) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self._on_changed = on_changed
        self._busy = False

        title = Gtk.Label(label=tr("Ключ Steam Web API"), xalign=0)
        title.add_css_class("heading")
        self.append(title)
        hint = muted_label(
            tr("Нужен, чтобы в приложении работал магазин Workshop. Ключ бесплатный и привязан "
            "к вашему аккаунту Steam: получите его на steamcommunity.com/dev/apikey, войдя "
            "в Steam. Ключ хранится только на этом компьютере."),
            wrap=True,
        )
        hint.set_margin_top(4)
        hint.set_margin_bottom(14)
        self.append(hint)

        self.state = muted_label("", wrap=True)
        self.state.set_margin_bottom(14)
        self.append(self.state)

        caption = muted_label(tr("Новый ключ"))
        caption.set_margin_bottom(6)
        self.append(caption)
        self.entry = Gtk.PasswordEntry()
        self.entry.set_show_peek_icon(True)
        self.entry.set_size_request(470, theme.CONTROL_H)
        self.entry.connect("activate", lambda _e: self.save())
        self.append(self.entry)

        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=theme.BUTTON_GAP)
        row.set_margin_top(14)
        save = make_button(tr("Сохранить"), "primary")
        save.connect("clicked", lambda _b: self.save())
        check = make_button(tr("Проверить"))
        check.connect("clicked", lambda _b: self.check())
        get = make_button(tr("Получить ключ"), "ghost")
        get.connect("clicked", lambda _b: _open_url(store.API_KEY_URL))
        self.remove_button = make_button(tr("Удалить"), "danger")
        self.remove_button.connect("clicked", lambda _b: self.remove())
        for button in (save, check, get):
            row.append(button)
        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        row.append(spacer)
        row.append(self.remove_button)
        self.append(row)

        self.note = muted_label("", wrap=True)
        self.note.set_margin_top(12)
        self.append(self.note)
        self.refresh_state()

    # ----- state -------------------------------------------------------

    def refresh_state(self) -> None:
        if store.key_from_environment():
            text, css = tr("Сейчас действует ключ из переменной WPE_STEAM_API_KEY. Он важнее ключа, сохранённого здесь."), "muted"
        else:
            hint = store.key_hint()
            if hint:
                text, css = f"{tr('Ключ сохранён: •••• ')}{hint}", "good"
            elif store.has_saved_key():
                text, css = tr("Сохранённый файл с ключом повреждён. Введите ключ заново."), "danger"
            else:
                text, css = tr("Ключ не задан. Без него магазин Workshop не работает."), "muted"
        self._set_note(self.state, text, css)
        self.remove_button.set_visible(store.has_saved_key())

    def _set_note(self, label: Gtk.Label, text: str, css: str) -> None:
        label.set_text(text)
        for name in ("good", "danger", "muted", "accent"):
            label.remove_css_class(name)
        label.add_css_class(css)

    def show_note(self, text: str, bad: bool = False) -> None:
        self._set_note(self.note, text, "danger" if bad else "good")

    # ----- actions -----------------------------------------------------

    def _changed(self, message: str) -> None:
        self.entry.set_text("")
        self.refresh_state()
        self.show_note(message)
        if self._on_changed is not None:
            self._on_changed()

    def save(self) -> None:
        try:
            store.save_api_key(self.entry.get_text())
        except store.StoreError as exc:
            self.show_note(str(exc), bad=True)
            return
        except OSError as exc:
            self.show_note(f"{tr('Не удалось сохранить ключ: ')}{exc}", bad=True)
            return
        self._changed(tr("Ключ сохранён. Магазин Workshop обновится."))

    def remove(self) -> None:
        store.delete_api_key()
        self._changed(tr("Сохранённый ключ удалён."))

    def check(self) -> None:
        if self._busy:
            return
        typed = self.entry.get_text().strip()
        if not typed and not store.api_key():
            self.show_note(tr("Сначала вставьте ключ."), bad=True)
            return
        self._busy = True
        self.show_note(tr("Проверяю ключ…"))

        def work() -> tuple[bool, str]:
            try:
                store.verify_api_key(typed or None)
            except store.StoreError as exc:
                return False, str(exc)
            return True, tr("Ключ работает: Steam принял запрос.")

        def done(result) -> None:
            self._busy = False
            ok, message = result
            self.show_note(message, bad=not ok)

        def failed(error: str) -> None:
            self._busy = False
            self.show_note(error, bad=True)

        run_background_checked(work, done, failed)


def open_key_window(parent_widget, on_changed: Callable[[], None]) -> None:
    """Steam key window opened from the store: closes after saving and refreshes the catalog."""
    window, content = _dialog_window(parent_widget, tr("Ключ Steam Web API"), "", 560, 420)

    def changed() -> None:
        window.close()
        on_changed()

    box = SteamKeyBox(on_changed=changed)
    box.set_margin_start(28)
    box.set_margin_end(28)
    box.set_margin_bottom(24)
    content.append(box)
    window.present()
    box.entry.grab_focus()
