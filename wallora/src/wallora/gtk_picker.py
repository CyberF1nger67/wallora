"""Wallpaper picker window on GTK 4: runs natively on Wayland (and on X11).

The window works on top of requests to the daemon. Shared parts (theme, sizes, background tasks) live in gtk_common.py,
the Workshop store in gtk_store.py, the link window in gtk_link.py.

Heavy operations (daemon requests, preview decoding) run in threads;
UI updates reach the main loop through GLib.idle_add.
"""

from __future__ import annotations
from .i18n import tr

from typing import Any, Callable

from . import theme
from .gtk_common import (
    dropdown_from_strings, GLib, GTK_ERROR, Gdk, Gio, Gtk, Pango, available, cover_pixbuf, css_text,
    display_problem, hairline, make_button, muted_label, run_background,
    run_background_checked,
)
from .gtk_details import DetailsMixin
from .gtk_filters import FilterMixin
from .gtk_link import open_link_window
from .gtk_settings import GlobalSettingsWindow
from .gtk_grid import GridMixin
from .gtk_preview import PreviewWindow
from .gtk_store import StoreView
from .pickerlogic import display_choices, display_label, short

APP_ID = "org.wallora.Picker"

__all__ = ["APP_ID", "GtkPicker", "available", "cover_pixbuf", "css_text", "run_gtk_picker"]


class GtkPicker(GridMixin, DetailsMixin, FilterMixin):
    """Main window of the wallpaper library on GTK 4."""

    def __init__(self, request: Callable[..., dict], app_id: str = APP_ID) -> None:
        self._request = request
        self._entries: list[dict[str, Any]] = []
        self._textures: dict[str, Any] = {}
        self._display_codes: dict[str, str] = {display_label("all"): "all"}
        self._query = ""
        # Download-date and size filters (see gtk_filters.py); they stay on across a rebuild.
        self._date_key = "any"
        self._size_key = "any"
        self._missing_note = ""
        self._search_timer = 0
        self._selected: dict[str, Any] | None = None
        self._store_view: StoreView | None = None
        self._store_visible = False
        self._settings_window = None
        self._preview: PreviewWindow | None = None
        self._status_after_load: str | None = None
        # Factory for the confirmation dialog; tests replace it so no window opens.
        self.alert_factory: Callable[[], Any] = Gtk.AlertDialog
        self.app = Gtk.Application(application_id=app_id, flags=Gio.ApplicationFlags.NON_UNIQUE)
        self.app.connect("activate", self._on_activate)

    # ----- launch -----------------------------------------------------

    def run(self) -> int:
        return self.app.run(None)

    def _on_language_changed(self, _code: str) -> None:
        # The signal comes from a widget in the settings window that is about to be
        # replaced, so the rebuild waits until that handler has returned.
        GLib.idle_add(self._rebuild_in_language)

    def _rebuild_in_language(self) -> bool:
        """Build the open windows again in the current language, in this same process.

        The new main window is created and shown before the old one is destroyed, so
        the application never has zero windows and does not quit.  The search text,
        selection and open preview are not kept: the windows are built fresh.
        """
        if self.window is None:
            return False
        reopen_settings = self._settings_window is not None and self._settings_window.window.get_visible()
        if self._settings_window is not None:
            self._settings_window.window.destroy()
            self._settings_window = None
        if self._preview is not None:
            self._preview.close()
            self._preview = None
        old = self.window
        self._on_close(old)
        self._store_view = None
        self._store_visible = False
        self._query = ""
        self._selected = None
        self.window = self._create_window(self.app)
        self.window.present()
        self.reload()
        old.destroy()
        if reopen_settings:
            self.open_global_settings()
        return False

    def _on_activate(self, app) -> None:
        # GTK dark theme: fields, switches and lists must match the window.
        Gtk.Settings.get_default().set_property("gtk-application-prefer-dark-theme", True)
        provider = Gtk.CssProvider()
        provider.load_from_string(css_text())
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )
        self.window = self._create_window(app)
        self.window.present()
        self.reload()

    def _create_window(self, app):
        """The main window with its whole UI, built in the current interface language."""
        window = Gtk.ApplicationWindow(application=app, title="wallora")
        window.add_css_class("picker")
        window.set_default_size(1240, 820)
        window.set_size_request(820, 540)
        window.set_child(self._build())
        key = Gtk.EventControllerKey()
        key.connect("key-pressed", self._on_key)
        window.add_controller(key)
        window.connect("close-request", self._on_close)
        return window

    def _on_close(self, _window) -> bool:
        if self._store_view is not None:
            self._store_view.discard()
        return False

    def _typing(self) -> bool:
        """Keys are not intercepted while the user is typing in an input field."""
        focus = self.window.get_focus()
        return isinstance(focus, Gtk.Editable)

    def _on_key(self, _ctrl, keyval, _code, _state) -> bool:
        if self._typing() or self._store_visible:
            return False
        if keyval == Gdk.KEY_space:
            self.open_preview()
            return True
        return False

    # ----- building the UI -------------------------------------------

    def _build(self) -> Gtk.Widget:
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        root.append(self._build_header())
        self._toolbar = self._build_toolbar()
        root.append(self._toolbar)
        root.append(hairline())
        self._pages = Gtk.Stack()
        self._pages.set_vexpand(True)
        self._pages.add_named(self._build_library(), "library")
        root.append(self._pages)
        root.append(hairline())
        root.append(self._build_footer())
        return root

    def _build_header(self) -> Gtk.Widget:
        bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        bar.add_css_class("topbar")
        bar.set_margin_start(26)
        bar.set_margin_end(26)
        bar.set_margin_top(20)
        bar.set_margin_bottom(20)

        brand = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        title_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        dot = Gtk.Label()
        dot.add_css_class("brand")
        dot.set_markup(f'<span foreground="{theme.ACCENT}">●</span>')
        title_row.append(dot)
        title = Gtk.Label(label="wallora", xalign=0)
        title.add_css_class("brand")
        title_row.append(title)
        badge = Gtk.Label(label="LINUX")
        badge.add_css_class("badge-linux")
        title_row.append(badge)
        brand.append(title_row)
        brand.append(muted_label(tr("Выберите обои для рабочего стола")))
        bar.append(brand)

        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        bar.append(spacer)

        self._actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=theme.BUTTON_GAP)
        refresh = make_button("", icon="view-refresh-symbolic")
        refresh.set_tooltip_text(tr("Обновить библиотеку"))
        refresh.connect("clicked", lambda _b: self.reload())
        self.store_button = make_button(tr("Магазин"), icon="folder-download-symbolic")
        self.store_button.connect("clicked", lambda _b: self.toggle_store())
        self._actions.append(self.store_button)
        self.link_button = make_button(tr("По ссылке"), icon="list-add-symbolic")
        self.link_button.connect("clicked", lambda _b: self.download_by_link())
        self._actions.append(self.link_button)
        self.settings_button = make_button(tr("Настройки"), icon="emblem-system-symbolic")
        self.settings_button.connect("clicked", lambda _b: self.open_global_settings())
        self._actions.append(self.settings_button)
        self._actions.append(refresh)
        bar.append(self._actions)
        return bar

    def _build_toolbar(self) -> Gtk.Widget:
        bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=theme.BUTTON_GAP)
        bar.set_margin_start(26)
        bar.set_margin_end(26)
        bar.set_margin_top(16)
        bar.set_margin_bottom(16)

        self.search = Gtk.SearchEntry(placeholder_text=tr("Поиск по названию или тегу…"))
        self.search.set_size_request(270, theme.CONTROL_H)
        self.search.connect("search-changed", self._on_search_changed)
        bar.append(self.search)
        bar.append(self._build_filter_button())

        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        bar.append(spacer)

        self.supported = Gtk.Switch(active=True)
        self.supported.set_valign(Gtk.Align.CENTER)
        self.supported.connect("notify::active", lambda _s, _p: self.reload())
        supported_label = muted_label(tr("Поддерживаемые"))
        bar.append(supported_label)
        bar.append(self.supported)

        divider = Gtk.Box()
        divider.add_css_class("hairline")
        divider.set_size_request(1, 22)
        bar.append(divider)

        bar.append(muted_label(tr("Монитор")))
        self.display = dropdown_from_strings([display_label("all")])
        self.display.set_size_request(168, theme.CONTROL_H)
        self.display.connect("notify::selected", lambda _d, _p: self._on_display_changed())
        bar.append(self.display)
        return bar

    def _build_library(self) -> Gtk.Widget:
        body = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        body.set_vexpand(True)
        body.append(self._build_grid())
        body.append(self._build_sidebar())
        return body

    _NAV_KEYS = ("Left", "Right", "Up", "Down", "Home", "End", "Page_Up", "Page_Down")

    # ----- wallpaper properties ----------------------------------------

    def _build_footer(self) -> Gtk.Widget:
        bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        bar.set_margin_start(26)
        bar.set_margin_end(26)
        bar.set_margin_top(8)
        bar.set_margin_bottom(8)
        self.status = muted_label(tr("Загрузка…"))
        self.status.set_hexpand(True)
        self.status.set_ellipsize(Pango.EllipsizeMode.END)
        bar.append(self.status)
        self.hint = muted_label(tr("Enter — применить"))
        self.hint.set_halign(Gtk.Align.END)
        self.hint.add_css_class("faint")
        bar.append(self.hint)
        return bar

    # ----- background tasks --------------------------------------------

    def _set_status(self, text: str) -> None:
        self.status.set_text(text)

    # ----- library -----------------------------------------------------

    def reload(self) -> None:
        self._set_status(tr("Загрузка библиотеки…"))
        supported = self.supported.get_active()

        def work():
            listing = self._request(
                "list", type=None, source=None, search=None,
                include_unsupported=not supported, missing=False,
            )
            displays = self._request("displays")
            return listing, displays

        run_background(work, self._on_loaded)

    def _on_loaded(self, result, error) -> None:
        if error is not None:
            self._set_status(error)
            return
        listing, displays = result
        self._entries = listing.get("wallpapers") or []
        pending, self._status_after_load = self._status_after_load, None
        self._fill_displays(displays if isinstance(displays, list) else [])
        self._fill_grid()
        missing = len(listing.get("missing") or [])
        self._missing_note = f"{tr('  ·  не скачано: ')}{missing}" if missing else ""
        self._update_filter_ui()
        self._set_status(pending or self._library_summary())

    def _fill_displays(self, displays: list[dict[str, Any]]) -> None:
        choices = display_choices(displays)
        labels = [display_label(code) for code in choices]
        self._display_codes = {display_label(code): code for code in choices}
        current = self._display_label_now()
        self.display.set_model(Gtk.StringList.new(labels))
        self.display.set_selected(labels.index(current) if current in labels else 0)

    def _display_label_now(self) -> str:
        model = self.display.get_model()
        index = self.display.get_selected()
        if model is None or index == Gtk.INVALID_LIST_POSITION:
            return display_label("all")
        return model.get_string(index)

    def _display_code(self) -> str:
        return self._display_codes.get(self._display_label_now(), "all")

    def _on_display_changed(self) -> None:
        self._update_buttons()

    # ----- preview -----------------------------------------------------

    # ----- selection and actions ---------------------------------------

    def apply_selected(self) -> None:
        entry = self._selected
        if entry is None:
            return
        display = self._display_code()
        ref = entry.get("ref") or entry.get("id")
        title = short(entry.get("title") or ref, 40)
        self._set_status(f"{tr('Применяю «')}{title}{tr('» на ')}{display_label(display).lower()}…")
        self.apply_button.set_sensitive(False)

        def work():
            return self._request("apply", display=display, ref=ref, overrides=None)

        def done(result, error) -> None:
            self.apply_button.set_sensitive(self._selected is not None)
            if error is not None:
                self._set_status(error)
                return
            errors = (result or {}).get("errors") or {}
            if errors:
                self._set_status(tr("Ошибка: ") + "; ".join(f"{k}: {v}" for k, v in errors.items()))
            else:
                targets = ", ".join((result or {}).get("displays") or [])
                self._set_status(f"{tr('Применено: ')}{title} → {targets}")

        run_background(work, done)

    def delete_selected(self) -> None:
        entry = self._selected
        if entry is None:
            return
        ref = entry.get("ref") or entry.get("id")
        title = short(entry.get("title") or ref, 60)
        try:
            plan = self._request("delete", ref=ref, confirm=False)
        except SystemExit as exc:
            self._set_status(str(exc) or tr("Не удалось удалить обои"))
            return

        lines = [f"{tr('Папка: ')}{plan.get('path')}"]
        if plan.get("displays"):
            lines.append(tr("Сейчас показывается на: ") + ", ".join(plan["displays"]) + tr(" (будет снято)."))
        if plan.get("steam_note"):
            lines.append(plan["steam_note"])

        dialog = self.alert_factory()
        dialog.set_message(f"{tr('Удалить «')}{title}{tr('» с диска?')}")
        dialog.set_detail("\n".join(lines))
        dialog.set_buttons([tr("Отмена"), tr("Удалить")])
        dialog.set_cancel_button(0)
        dialog.set_default_button(0)

        def answered(dlg, result) -> None:
            try:
                choice = dlg.choose_finish(result)
            except GLib.Error:
                return  # dialog closed without an answer
            if choice != 1:
                return
            self._run_delete(ref, title)

        dialog.choose(self.window, None, answered)

    def _run_delete(self, ref: str, title: str) -> None:
        self._set_status(f"{tr('Удаляю «')}{title}»…")

        def work():
            return self._request("delete", ref=ref, confirm=True)

        def done(_result) -> None:
            self._selected = None
            # Show the deletion result after reloading the library, otherwise its status would overwrite it.
            self._status_after_load = f"{tr('Удалено: ')}{title}"
            self.reload()

        run_background_checked(work, done, self._set_status)

    # ----- preview ---------------------------------------------------

    def open_preview(self) -> None:
        """Space or click on a preview: fullscreen view of the current wallpaper."""
        if self._typing() or self._store_visible or self._selected is None:
            return
        entries = self._visible_entries()
        current = self._selected
        ref = current.get("ref") or current.get("id")
        index = next((i for i, e in enumerate(entries) if (e.get("ref") or e.get("id")) == ref), None)
        if index is None:
            return
        if self._preview is not None:
            self._preview.close()
        self._preview = PreviewWindow(
            self.window, entries, index,
            on_apply=self._preview_apply, on_move=lambda i: self._select_entry(entries[i]),
        )
        self._preview.show()

    def _preview_apply(self, index: int) -> None:
        entries = self._visible_entries()
        if 0 <= index < len(entries):
            self._select_entry(entries[index])
        if self._preview is not None:
            self._preview.close()
            self._preview = None
        self.apply_selected()

    # ----- download by link -------------------------------------------

    def download_by_link(self) -> None:
        """Asks for a Workshop link and passes it to Steam (in the background)."""

        def submit(text: str) -> None:
            from .workshop import open_workshop_item  # the name is read on submit, not on open

            def done(result, error) -> None:
                if error is not None:
                    self._set_status(error)
                    return
                _ok, message = result
                self._set_status(message)

            run_background(lambda: open_workshop_item(text), done)

        self._link_window = open_link_window(self.window, submit)

    # ----- store -------------------------------------------------------

    def toggle_store(self) -> None:
        """Switches the window between the library and the Workshop store."""
        if self._store_view is None:
            self._store_view = StoreView(self._set_status, self._on_store_installed)
            self._pages.add_named(self._store_view.root, "store")
        if self._store_visible:
            self._pages.set_visible_child_name("library")
            self._toolbar.set_visible(True)
            self.store_button.set_child(_button_child(tr("Магазин"), "folder-download-symbolic"))
            self._store_visible = False
        else:
            self._pages.set_visible_child_name("store")
            self._toolbar.set_visible(False)
            self.store_button.set_child(_button_child(tr("Библиотека"), "go-previous-symbolic"))
            self._store_visible = True
            self._store_view.show()

    # ----- global settings --------------------------------------------

    def open_global_settings(self) -> None:
        """Opens settings once: a repeated click raises the already open window."""
        existing = self._settings_window
        if existing is not None and existing.window.get_visible():
            existing.window.present()
            return

        def work():
            return self._request("get-global")

        def done(info) -> None:
            self._settings_window = GlobalSettingsWindow(
                self.window, self._request, (info or {}).get("settings") or {},
                self._after_global_saved, on_steam_key=self._on_steam_key_changed,
                on_language_changed=self._on_language_changed,
            )
            self._settings_window.window.present()

        run_background_checked(work, done, self._set_status)

    def _after_global_saved(self, _result: dict) -> None:
        self._set_status(tr("Общие настройки сохранены и применены."))

    def _on_steam_key_changed(self) -> None:
        # The store that is open now is reloaded with the new key; otherwise it reloads when shown.
        if self._store_visible and self._store_view is not None:
            self._store_view.reload()

    def _on_store_installed(self) -> None:
        def work():
            try:
                self._request("rescan")
            except SystemExit:
                pass

        run_background(work, lambda _r, _e: self.reload())


def _button_child(text: str, icon: str) -> Gtk.Widget:
    box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    box.append(Gtk.Image.new_from_icon_name(icon))
    box.append(Gtk.Label(label=text))
    return box


def run_gtk_picker(request: Callable[..., dict]) -> int:
    """Entry point: opens the GTK 4 window or reports why that failed."""
    if not available():
        print(f"{tr('Для окна на GTK нужен PyGObject и GTK 4: ')}{GTK_ERROR}")
        return 1
    problem = display_problem()
    if problem:
        print(problem)
        return 1
    return GtkPicker(request).run()
