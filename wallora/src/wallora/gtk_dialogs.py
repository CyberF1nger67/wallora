"""GTK 4 dialogs: Steam key, global settings, preview, Workshop link.

Each window is built from requests to the daemon and to workshop_store. Heavy operations go through run_background_checked.
"""

from __future__ import annotations
from .i18n import tr

from typing import Callable

from . import theme
from . import workshop_store as store
from .gtk_common import (
    Gdk,
    dropdown_from_strings,
    Gio,
    Gtk,
    hairline,
    make_button,
    muted_label,
    run_background_checked,
)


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


def _open_url(url: str) -> None:
    try:
        Gio.AppInfo.launch_default_for_uri(url, None)
    except Exception:  # no link handler: the user will copy the address manually
        pass


def _dialog_window(parent_widget, title: str, subtitle: str, width: int, height: int):
    """Common window frame: title, subtitle, separator. Returns (window, body)."""
    window = Gtk.Window(title=title)
    window.add_css_class("dialog")
    window.set_modal(True)
    window.set_default_size(width, height)
    root = parent_widget.get_root() if parent_widget is not None else None
    if isinstance(root, Gtk.Window):
        window.set_transient_for(root)
    window.set_resizable(True)

    body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
    header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
    header.set_margin_start(28)
    header.set_margin_end(20)
    header.set_margin_top(20)
    header.set_margin_bottom(20)
    titles = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
    head = Gtk.Label(label=title, xalign=0)
    head.add_css_class("brand")
    titles.append(head)
    if subtitle:
        titles.append(muted_label(subtitle))
    titles.set_hexpand(True)
    header.append(titles)
    close = make_button("", "ghost", icon="window-close-symbolic")
    close.connect("clicked", lambda _b: window.close())
    header.append(close)
    body.append(header)
    body.append(hairline())
    content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
    content.set_vexpand(True)
    body.append(content)
    window.set_child(body)
    return window, content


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


def hairline_v() -> Gtk.Widget:
    line = Gtk.Box()
    line.add_css_class("hairline")
    line.set_size_request(1, -1)
    return line


# ----- global settings ------------------------------------------------------

class GlobalSettingsWindow:
    """Global settings: sections on the left, fields on the right. Saving uses set-global.

    The performance mode fills the fields with the preset values; editing a field by hand
    switches the mode to "Custom".
    """

    def __init__(self, parent_widget, request: Callable[..., dict], current: dict,
                 on_saved: Callable[[dict], None], on_steam_key: Callable[[], None] | None = None,
                 on_language_changed: Callable[[str], None] | None = None) -> None:
        from .gtk_forms import GtkFieldForm
        from .settings_schema import GROUPS, MODE_HINTS, MODE_LABELS, SETTINGS_NOTE, STEAM_NOTE, STEAM_PAGE, detect_mode

        self._request = request
        self._on_saved = on_saved
        self._on_language_changed = on_language_changed
        self._form = GtkFieldForm(stacked=False)
        self._mode_codes = [code for code, _label in MODE_LABELS]

        self.window, content = _dialog_window(parent_widget, tr("Настройки"),
                                              tr("Общие параметры для всех обоев"), 880, 640)
        self.window.set_size_request(820, 540)
        key = Gtk.EventControllerKey()
        key.connect("key-pressed", self._on_key)
        self.window.add_controller(key)

        body = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        body.set_vexpand(True)
        rail = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        rail.add_css_class("rail")
        rail.set_size_request(220, -1)
        rail_head = Gtk.Label(label=tr("РАЗДЕЛЫ"), xalign=0)
        rail_head.add_css_class("section")
        rail_head.set_margin_start(18)
        rail_head.set_margin_top(18)
        rail_head.set_margin_bottom(10)
        rail.append(rail_head)

        self._stack = Gtk.Stack()
        self._stack.set_hexpand(True)
        self._stack.set_vexpand(True)
        self._nav = Gtk.ListBox()
        self._nav.add_css_class("nav")
        self._nav.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self._nav.connect("row-selected", self._on_row_selected)
        self._pages: dict[str, str] = {}

        pages = [("mode", tr("Режим"))] + [(title, tr(title)) for title, _rows in GROUPS] + [(STEAM_PAGE, "Steam")]
        for name, label in pages:
            row = Gtk.ListBoxRow()
            row.page = name  # type: ignore[attr-defined]
            row.set_child(Gtk.Label(label=label, xalign=0))
            self._nav.append(row)
            self._pages[name] = label
        rail.append(self._nav)
        body.append(rail)
        body.append(hairline_v())

        # pages on the right
        self._mode_dropdown = dropdown_from_strings([tr(label) for _c, label in MODE_LABELS])
        self._mode_dropdown.set_size_request(260, theme.CONTROL_H)
        self._mode_hint = muted_label("", wrap=True)
        self._mode_hint.set_max_width_chars(60)
        mode_box = self._page_box(tr("Режим"), SETTINGS_NOTE)
        from .i18n import get_language

        lang_title = Gtk.Label(label=tr("Язык интерфейса"), xalign=0)
        lang_title.add_css_class("heading")
        self._lang_codes = ["ru", "en"]
        self._lang_dropdown = dropdown_from_strings(["Русский", "English"])
        self._lang_dropdown.set_size_request(260, theme.CONTROL_H)
        self._lang_dropdown.set_selected(self._lang_codes.index(get_language()))
        self._lang_dropdown.connect("notify::selected", self._on_language_selected)
        self._lang_dropdown.set_margin_bottom(18)
        mode_box.append(lang_title)
        mode_box.append(self._lang_dropdown)
        mode_title = Gtk.Label(label=tr("Режим производительности"), xalign=0)
        mode_title.add_css_class("heading")
        mode_box.append(mode_title)
        mode_box.append(self._mode_dropdown)
        self._mode_hint.set_margin_top(14)
        mode_box.append(self._mode_hint)
        self._stack.add_named(self._scroll(mode_box), "mode")

        for title, rows in GROUPS:
            box = self._page_box(title, SETTINGS_NOTE)
            for key_name, label, kind, extra in rows:
                self._form.add(box, key_name, label, kind, extra, current.get(key_name))
            self._stack.add_named(self._scroll(box), title)

        steam_box = self._page_box("Steam", STEAM_NOTE)
        steam_box.append(SteamKeyBox(on_changed=on_steam_key))
        self._stack.add_named(self._scroll(steam_box), STEAM_PAGE)

        mode = detect_mode(current)
        self._mode_dropdown.set_selected(self._mode_codes.index(mode))
        self._mode_hint.set_text(tr(MODE_HINTS[mode]))
        self._mode_dropdown.connect("notify::selected", self._on_mode_selected)

        body.append(self._stack)
        content.append(body)
        content.append(hairline())
        content.append(self._footer())

        self._nav.select_row(self._nav.get_row_at_index(0))

    # ----- pages -----------------------------------------------------

    def _page_box(self, title: str, note: str) -> Gtk.Box:
        title, note = tr(title), tr(note)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        box.set_margin_start(28)
        box.set_margin_end(28)
        box.set_margin_top(4)
        box.set_margin_bottom(12)
        head = Gtk.Label(label=title, xalign=0)
        head.add_css_class("heading")
        head.set_margin_top(18)
        box.append(head)
        box.append(muted_label(note, wrap=True))
        return box

    def _scroll(self, child: Gtk.Widget) -> Gtk.ScrolledWindow:
        scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        scroll.set_vexpand(True)
        scroll.set_hexpand(True)
        scroll.set_child(child)
        return scroll

    def _footer(self) -> Gtk.Widget:
        bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=theme.BUTTON_GAP)
        bar.set_margin_start(28)
        bar.set_margin_end(28)
        bar.set_margin_top(14)
        bar.set_margin_bottom(14)
        self._error = muted_label("", wrap=True)
        self._error.set_hexpand(True)
        bar.append(self._error)
        cancel = make_button(tr("Отмена"))
        cancel.connect("clicked", lambda _b: self.window.close())
        save = make_button(tr("Сохранить"), "primary")
        save.connect("clicked", lambda _b: self.save())
        bar.append(cancel)
        bar.append(save)
        return bar

    # ----- events ------------------------------------------------------

    def _on_key(self, _ctrl, keyval, _code, _state) -> bool:
        if keyval == Gdk.KEY_Escape:
            self.window.close()
            return True
        return False

    def _on_row_selected(self, _listbox, row) -> None:
        if row is not None:
            self._stack.set_visible_child_name(row.page)  # type: ignore[attr-defined]

    def _on_language_selected(self, dropdown, _param) -> None:
        from .i18n import set_language
        from .settings_schema import save_language

        code, error = save_language(self._request, self._lang_codes[dropdown.get_selected()])
        if error:
            self._error.set_text(error)
            return
        set_language(code)
        if self._on_language_changed is not None:
            self._on_language_changed(code)

    def _on_mode_selected(self, _dropdown, _param) -> None:
        from .settings_schema import mode_changes

        index = self._mode_dropdown.get_selected()
        mode = self._mode_codes[index] if index < len(self._mode_codes) else "custom"
        hint, values = mode_changes(mode)
        self._mode_hint.set_text(tr(hint))
        for key_name, value in values.items():
            self._form.set_value(key_name, value)

    def save(self) -> None:
        from .settings_schema import save_global

        result, error = save_global(self._form.values, self._request)
        if error is not None:
            self._error.set_text(error)
            return
        self.window.close()
        self._on_saved(result)


# ----- download by link ----------------------------------------------------

def open_link_window(parent_widget, on_submit: Callable[[str], None]) -> Gtk.Window:
    """Download wallpapers window: paste a Workshop link or id; Enter or "Add" submits.

    on_submit receives non-empty text; the request to Steam itself
    is made by the caller in the background.
    """
    window, content = _dialog_window(parent_widget, tr("Скачать обои"),
                                     tr("Вставьте ссылку на страницу Workshop или её id."), 520, 260)
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
    box.set_margin_start(28)
    box.set_margin_end(28)
    box.set_margin_bottom(22)
    entry = Gtk.Entry()
    entry.set_placeholder_text("https://steamcommunity.com/sharedfiles/filedetails/?id=…")
    entry.set_size_request(-1, theme.CONTROL_H)
    box.append(entry)
    note = muted_label("", wrap=True)
    note.set_margin_top(8)
    box.append(note)

    row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=theme.BUTTON_GAP)
    row.set_margin_top(16)
    spacer = Gtk.Box()
    spacer.set_hexpand(True)
    row.append(spacer)
    cancel = make_button(tr("Отмена"))
    cancel.connect("clicked", lambda _b: window.close())
    add = make_button(tr("Добавить"), "primary")
    row.append(cancel)
    row.append(add)
    box.append(row)
    content.append(box)

    def submit(*_args) -> None:
        text = entry.get_text().strip()
        if not text:
            note.set_text(tr("Вставьте ссылку или id."))
            note.add_css_class("danger")
            return
        window.close()
        on_submit(text)

    add.connect("clicked", submit)
    entry.connect("activate", submit)
    key = Gtk.EventControllerKey()

    def on_key(_c, keyval, _code, _state) -> bool:
        if keyval == Gdk.KEY_Escape:
            window.close()
            return True
        return False

    key.connect("key-pressed", on_key)
    window.add_controller(key)
    # Access for tests and callers: the field text and submit.
    window.entry = entry  # type: ignore[attr-defined]
    window.note = note  # type: ignore[attr-defined]
    window.submit = submit  # type: ignore[attr-defined]
    window.present()
    entry.grab_focus()
    return window
