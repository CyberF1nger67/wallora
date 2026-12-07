"""Окно выбора обоев на GTK 4: работает нативно на Wayland (и на X11).

Это новая реализация интерфейса поверх тех же запросов к демону, что и Tk-версия
(`picker.py`). Общие части (тема, размеры, фоновые задачи) лежат в gtk_common.py,
магазин Workshop — в gtk_store.py, диалоги — в gtk_dialogs.py.

Тяжёлые операции (запросы к демону, декодирование превью) идут в потоках;
обновления интерфейса попадают в главный цикл через GLib.idle_add.
"""

from __future__ import annotations

import os
from typing import Any, Callable

from . import theme
from .gtk_common import (  # noqa: F401  (часть имён реэкспортируется для тестов и других модулей)
    CARD_W,
    dropdown_from_strings,
    GLib,
    GTK_ERROR,
    Gdk,
    Gio,
    Gtk,
    PREVIEW_H,
    PREVIEW_W,
    Pango,
    SIDEBAR_W,
    THUMB_H,
    THUMB_POOL,
    available,
    clipped,
    cover_pixbuf,
    css_text,
    display_problem,
    hairline,
    make_button,
    muted_label,
    run_background,
)
from .gtk_dialogs import GlobalSettingsWindow, open_link_window
from .gtk_forms import GtkFieldForm
from .gtk_preview import PreviewWindow
from .gtk_store import StoreView
from .pickerlogic import (
    TYPE_NAMES,
    display_choices,
    display_label,
    filter_entries,
    plain_text,
    property_field,
    short,
)

APP_ID = "org.wpe_linux.Picker"
SEARCH_DELAY_MS = 150


class GtkPicker:
    """Главное окно библиотеки обоев на GTK 4."""

    def __init__(self, request: Callable[..., dict]) -> None:
        self._request = request
        self._entries: list[dict[str, Any]] = []
        self._textures: dict[str, Any] = {}
        self._display_codes: dict[str, str] = {display_label("all"): "all"}
        self._query = ""
        self._search_timer = 0
        self._selected: dict[str, Any] | None = None
        self._store_view: StoreView | None = None
        self._store_visible = False
        self._settings_window = None
        self._preview: PreviewWindow | None = None
        self._status_after_load: str | None = None
        # Фабрика диалога подтверждения; тесты подменяют её, чтобы не открывать окно.
        self.alert_factory: Callable[[], Any] = Gtk.AlertDialog
        self.app = Gtk.Application(application_id=APP_ID, flags=Gio.ApplicationFlags.NON_UNIQUE)
        self.app.connect("activate", self._on_activate)

    # ----- запуск ------------------------------------------------------

    def run(self) -> int:
        return self.app.run(None)

    def _on_activate(self, app) -> None:
        # Тёмная тема GTK: поля, переключатели и списки должны совпадать с окном.
        Gtk.Settings.get_default().set_property("gtk-application-prefer-dark-theme", True)
        provider = Gtk.CssProvider()
        provider.load_from_string(css_text())
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )
        self.window = Gtk.ApplicationWindow(application=app, title="Wallpaper Engine для Linux")
        self.window.add_css_class("picker")
        self.window.set_default_size(1240, 820)
        self.window.set_size_request(820, 540)
        self.window.set_child(self._build())
        key = Gtk.EventControllerKey()
        key.connect("key-pressed", self._on_key)
        self.window.add_controller(key)
        self.window.connect("close-request", self._on_close)
        self.window.present()
        self.reload()

    def _on_close(self, _window) -> bool:
        if self._store_view is not None:
            self._store_view.discard()
        return False

    def _typing(self) -> bool:
        """Клавиши не перехватываем, пока пользователь печатает в поле ввода."""
        focus = self.window.get_focus()
        return isinstance(focus, Gtk.Editable)

    def _on_key(self, _ctrl, keyval, _code, _state) -> bool:
        if self._typing() or self._store_visible:
            return False
        if keyval == Gdk.KEY_space:
            self.open_preview()
            return True
        return False

    # ----- сборка интерфейса -------------------------------------------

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
        title = Gtk.Label(label="Wallpaper Engine", xalign=0)
        title.add_css_class("brand")
        title_row.append(title)
        badge = Gtk.Label(label="LINUX")
        badge.add_css_class("badge-linux")
        title_row.append(badge)
        brand.append(title_row)
        brand.append(muted_label("Выберите обои для рабочего стола"))
        bar.append(brand)

        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        bar.append(spacer)

        self._actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=theme.BUTTON_GAP)
        refresh = make_button("", icon="view-refresh-symbolic")
        refresh.set_tooltip_text("Обновить библиотеку")
        refresh.connect("clicked", lambda _b: self.reload())
        self.store_button = make_button("Магазин", icon="folder-download-symbolic")
        self.store_button.connect("clicked", lambda _b: self.toggle_store())
        self._actions.append(self.store_button)
        self.link_button = make_button("По ссылке", icon="list-add-symbolic")
        self.link_button.connect("clicked", lambda _b: self.download_by_link())
        self._actions.append(self.link_button)
        self.settings_button = make_button("Настройки", icon="emblem-system-symbolic")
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

        self.search = Gtk.SearchEntry(placeholder_text="Поиск по названию или тегу…")
        self.search.set_size_request(320, theme.CONTROL_H)
        self.search.connect("search-changed", self._on_search_changed)
        bar.append(self.search)

        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        bar.append(spacer)

        self.supported = Gtk.Switch(active=True)
        self.supported.set_valign(Gtk.Align.CENTER)
        self.supported.connect("notify::active", lambda _s, _p: self.reload())
        supported_label = muted_label("Поддерживаемые")
        bar.append(supported_label)
        bar.append(self.supported)

        divider = Gtk.Box()
        divider.add_css_class("hairline")
        divider.set_size_request(1, 22)
        bar.append(divider)

        bar.append(muted_label("Монитор"))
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

    def _build_grid(self) -> Gtk.Widget:
        self.flow = Gtk.FlowBox()
        self.flow.set_valign(Gtk.Align.START)
        self.flow.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.flow.set_homogeneous(True)
        self.flow.set_hexpand(True)
        self.flow.set_min_children_per_line(1)
        self.flow.set_max_children_per_line(30)
        self.flow.set_column_spacing(theme.BUTTON_GAP * 2)
        self.flow.set_row_spacing(theme.BUTTON_GAP * 2)
        self.flow.set_margin_start(14)
        self.flow.set_margin_top(10)
        self.flow.set_margin_end(10)
        self.flow.set_margin_bottom(10)
        self.flow.set_filter_func(self._filter_card)
        self.flow.connect("selected-children-changed", self._on_selection_changed)

        # Viewport сам прокручивает к фокусу и при клике мышью двигает сетку.
        # Отключаем это, а для стрелок/PageUp/PageDown подтягиваем карточку вручную.
        viewport = Gtk.Viewport()
        viewport.set_scroll_to_focus(False)
        viewport.set_child(self.flow)
        self._scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        self._scroller.set_hexpand(True)
        self._scroller.set_vexpand(True)
        self._scroller.set_child(viewport)
        keys = Gtk.EventControllerKey()
        keys.connect("key-released", self._on_grid_key)
        self.flow.add_controller(keys)
        return self._scroller

    _NAV_KEYS = ("Left", "Right", "Up", "Down", "Home", "End", "Page_Up", "Page_Down")

    def _on_grid_key(self, _ctrl, keyval, _code, _state) -> None:
        if keyval in [getattr(Gdk, f"KEY_{name}") for name in self._NAV_KEYS]:
            GLib.idle_add(self._reveal_selected)

    def _reveal_selected(self) -> bool:
        """Минимальная прокрутка, чтобы выбранная карточка была видна целиком."""
        selected = self.flow.get_selected_children()
        if not selected:
            return False
        bounds = selected[0].compute_bounds(self.flow)
        if not bounds[0]:
            return False
        rect = bounds[1]
        adj = self._scroller.get_vadjustment()
        top, bottom = rect.get_y(), rect.get_y() + rect.get_height()
        if top < adj.get_value():
            adj.set_value(top - 10)
        elif bottom > adj.get_value() + adj.get_page_size():
            adj.set_value(bottom - adj.get_page_size() + 10)
        return False

    def _build_sidebar(self) -> Gtk.Widget:
        side = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        side.add_css_class("sidebar")
        side.set_size_request(SIDEBAR_W, -1)
        panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        panel.set_margin_start(22)
        panel.set_margin_end(22)
        panel.set_margin_top(20)
        panel.set_margin_bottom(20)
        side.append(panel)
        panel.set_hexpand(False)

        self.preview = Gtk.Picture()
        self.preview.set_content_fit(Gtk.ContentFit.COVER)
        self.preview.set_size_request(PREVIEW_W, PREVIEW_H)
        self.preview.add_css_class("thumb")
        click = Gtk.GestureClick()
        click.connect("released", lambda _g, _n, _x, _y: self.open_preview())
        self.preview.add_controller(click)
        panel.append(clipped(self.preview, PREVIEW_W, PREVIEW_H))

        # Заголовок переносится не больше чем на две строки и обрезается многоточием.
        # max_width_chars задаёт натуральную ширину, поэтому длинное название не
        # раздвигает панель (в новых GTK без него перенос считает всю строку).
        self.title = Gtk.Label(label="Ничего не выбрано", xalign=0)
        self.title.add_css_class("brand")
        self.title.set_wrap(True)
        self.title.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
        self.title.set_ellipsize(Pango.EllipsizeMode.END)
        self.title.set_lines(2)
        self.title.set_max_width_chars(24)
        self.title.set_margin_top(16)
        panel.append(self.title)

        self.meta = muted_label("Выберите обои из библиотеки", wrap=True)
        self.meta.set_ellipsize(Pango.EllipsizeMode.END)
        self.meta.set_lines(2)
        self.meta.set_max_width_chars(34)
        self.meta.set_margin_top(3)
        panel.append(self.meta)

        self.tags = muted_label("", wrap=True)
        self.tags.add_css_class("faint")
        self.tags.set_ellipsize(Pango.EllipsizeMode.END)
        self.tags.set_lines(2)
        self.tags.set_max_width_chars(34)
        self.tags.set_margin_top(6)
        panel.append(self.tags)

        buttons = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=theme.BUTTON_GAP)
        buttons.set_margin_top(16)
        self.apply_button = make_button("Применить", "primary")
        self.apply_button.connect("clicked", lambda _b: self.apply_selected())
        buttons.append(self.apply_button)
        self.save_props_button = make_button("Сохранить свойства")
        self.save_props_button.connect("clicked", lambda _b: self.save_props())
        buttons.append(self.save_props_button)
        self.delete_button = make_button("Удалить обои", "danger")
        self.delete_button.connect("clicked", lambda _b: self.delete_selected())
        buttons.append(self.delete_button)
        panel.append(buttons)

        props_head = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=7)
        props_head.set_margin_top(18)
        props_head.append(hairline())
        section = Gtk.Label(label="СВОЙСТВА", xalign=0)
        section.add_css_class("section")
        section.set_margin_top(8)
        props_head.append(section)
        panel.append(props_head)

        self._props_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self._props_box.set_margin_end(6)
        props_scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        props_scroll.set_vexpand(True)
        props_scroll.set_child(self._props_box)
        panel.append(props_scroll)

        self._props_ref: str | None = None
        self._props_form: GtkFieldForm | None = None
        self._clear_props("Выберите обои")
        self._set_selection_enabled(False)

        # Окно прокрутки с EXTERNAL по горизонтали не подстраивается под ширину
        # содержимого: длинное название или поле свойств не растягивают сайдбар,
        # а значит сетка слева не перестраивается при выборе другого обоя.
        # По вертикали (NEVER) ребёнок получает всю высоту, vexpand свойств работает.
        # Горизонтальная прокрутка выключена, а ширина задана явно: минимальная ширина
        # окна не зависит от содержимого. Всё, что шире панели (длинная строка
        # в описании, поле значения), обрезается, а не раздвигает окно.
        wrapper = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER,
                                     vscrollbar_policy=Gtk.PolicyType.NEVER)
        wrapper.set_propagate_natural_width(False)
        wrapper.set_min_content_width(SIDEBAR_W)
        wrapper.set_hexpand(False)
        wrapper.set_size_request(SIDEBAR_W, -1)
        wrapper.set_child(side)
        side.set_size_request(-1, -1)
        return wrapper

    # ----- свойства обоев ----------------------------------------------

    def _clear_props(self, text: str | None) -> None:
        self._props_form = None
        child = self._props_box.get_first_child()
        while child is not None:
            following = child.get_next_sibling()
            self._props_box.remove(child)
            child = following
        if text:
            label = muted_label(text, wrap=True)
            label.set_margin_top(4)
            self._props_box.append(label)

    def _load_props(self, entry: dict[str, Any]) -> None:
        ref = entry.get("ref") or entry.get("id")
        self._props_ref = ref
        self._clear_props("Загрузка свойств…")

        def work():
            return self._request("wallpaper-settings", ref=ref)

        def done(info, error) -> None:
            if ref != self._props_ref:
                return  # пользователь уже выбрал другие обои
            if error is not None or info is None:
                self._clear_props("Не удалось загрузить свойства.")
                return
            self._build_props(info)

        run_background(work, done)

    def _build_props(self, info: dict[str, Any]) -> None:
        properties = info.get("properties") or {}
        stored = (info.get("settings") or {}).get("properties") or {}
        self._clear_props(None)
        if not properties:
            self._clear_props("У этих обоев нет настраиваемых свойств.")
            return
        form = GtkFieldForm(stacked=True)
        for key, item in properties.items():
            item = item if isinstance(item, dict) else {"value": item}
            kind, extra = property_field(item)
            label = plain_text(str(item.get("text") or key)) or key
            if kind == "info":
                form.add_info(self._props_box, label)
                continue
            value = stored.get(key, item.get("value"))
            form.add(self._props_box, key, label, kind, extra, value)
        self._props_form = form

    def save_props(self) -> None:
        if self._selected is None or self._props_form is None or self._props_ref is None:
            return
        ref = self._props_ref
        try:
            props = self._props_form.values()
        except ValueError as exc:
            self._set_status(f"Проверьте значения свойств: {exc}")
            return

        def work():
            return self._request("set-wallpaper-settings", ref=ref, values={"properties": props})

        def done(result, error) -> None:
            if error is not None:
                self._set_status(error)
                return
            assigned = (result or {}).get("displays") or []
            if assigned:
                self._set_status(f"Свойства сохранены и применены на: {', '.join(assigned)}")
            else:
                self._set_status("Свойства сохранены. Они применятся при выборе этих обоев.")

        run_background(work, done)

    def _build_footer(self) -> Gtk.Widget:
        bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        bar.set_margin_start(26)
        bar.set_margin_end(26)
        bar.set_margin_top(8)
        bar.set_margin_bottom(8)
        self.status = muted_label("Загрузка…")
        self.status.set_hexpand(True)
        self.status.set_ellipsize(Pango.EllipsizeMode.END)
        bar.append(self.status)
        self.hint = muted_label("Enter — применить")
        self.hint.set_halign(Gtk.Align.END)
        self.hint.add_css_class("faint")
        bar.append(self.hint)
        return bar

    # ----- фоновые задачи ----------------------------------------------

    def _set_status(self, text: str) -> None:
        self.status.set_text(text)

    # ----- библиотека --------------------------------------------------

    def reload(self) -> None:
        self._set_status("Загрузка библиотеки…")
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
        note = f"  ·  не скачано: {missing}" if missing else ""
        self._set_status(pending or f"Обоев: {len(self._entries)}{note}")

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

    def _fill_grid(self) -> None:
        """Строит карточки один раз на загрузку; поиск лишь скрывает их фильтром."""
        child = self.flow.get_first_child()
        while child is not None:
            following = child.get_next_sibling()
            self.flow.remove(child)
            child = following
        self._selected = None
        for entry in self._entries:
            self.flow.append(self._make_card(entry))
        self.flow.invalidate_filter()
        self._set_selection_enabled(False)
        self._show_sidebar(None)

    def _make_card(self, entry: dict[str, Any]) -> Gtk.FlowBoxChild:
        child = Gtk.FlowBoxChild()
        child.set_halign(Gtk.Align.START)
        child.set_hexpand(False)
        child.add_css_class("card")
        child.entry = entry  # type: ignore[attr-defined]
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        box.set_size_request(CARD_W, -1)
        box.set_halign(Gtk.Align.START)
        box.set_hexpand(False)

        overlay = Gtk.Overlay()
        picture = Gtk.Picture()
        picture.set_content_fit(Gtk.ContentFit.COVER)
        picture.set_can_shrink(True)
        picture.set_hexpand(False)
        picture.set_size_request(CARD_W - 4, THUMB_H - 4)
        picture.add_css_class("thumb")
        overlay.set_child(picture)
        type_name = TYPE_NAMES.get(entry.get("type") or "", entry.get("type") or "")
        if type_name:
            badge = Gtk.Label(label=type_name.upper())
            badge.add_css_class("card-badge")
            badge.set_halign(Gtk.Align.START)
            badge.set_valign(Gtk.Align.START)
            overlay.add_overlay(badge)
        box.append(overlay)

        title = Gtk.Label(label=entry.get("title") or "Без названия", xalign=0)
        title.add_css_class("card-title")
        title.set_ellipsize(Pango.EllipsizeMode.END)
        title.set_max_width_chars(26)
        title.set_margin_top(10)
        box.append(title)

        meta_bits = [type_name or "обои"]
        if entry.get("audio"):
            meta_bits.append("звук")
        if not entry.get("supported"):
            meta_bits.append("не поддерживается")
        box.append(muted_label("  ·  ".join(meta_bits)))

        child.set_child(box)
        self._load_thumb(entry.get("preview"), (CARD_W - 4, THUMB_H - 4), picture)
        return child

    def _filter_card(self, child: Gtk.FlowBoxChild) -> bool:
        entry = getattr(child, "entry", None)
        if entry is None:
            return True
        return bool(filter_entries([entry], self._query))

    def _on_search_changed(self, entry) -> None:
        if self._search_timer:
            GLib.source_remove(self._search_timer)
        self._search_timer = GLib.timeout_add(SEARCH_DELAY_MS, self._apply_search, entry.get_text())

    def _apply_search(self, text: str) -> bool:
        self._search_timer = 0
        self._query = text
        self.flow.invalidate_filter()
        return False

    # ----- превью -------------------------------------------------------

    def _load_thumb(self, path: str | None, size: tuple[int, int], picture) -> None:
        """Декодирует картинку в фоне и ставит её в picture (кэш по пути и размеру)."""
        if not path or not os.path.isfile(path):
            return
        key = (path, size)
        cached = self._textures.get(key)
        if cached is not None:
            picture.set_paintable(cached)
            return

        def done(pixbuf, _error) -> None:
            if pixbuf is None:
                return  # битый файл — карточка останется без картинки
            texture = Gdk.Texture.new_for_pixbuf(pixbuf)
            self._textures[key] = texture
            picture.set_paintable(texture)

        run_background(lambda: cover_pixbuf(path, size), done, executor=THUMB_POOL)

    def _show_sidebar(self, entry: dict[str, Any] | None) -> None:
        if entry is None:
            self.title.set_text("Ничего не выбрано")
            self.meta.set_text("Выберите обои из библиотеки")
            self.tags.set_text("")
            self.preview.set_paintable(None)
            return
        self.title.set_text(entry.get("title") or "Без названия")
        self.title.set_tooltip_text(entry.get("title") or "Без названия")
        bits = [TYPE_NAMES.get(entry.get("type") or "", entry.get("type") or "?")]
        if entry.get("id"):
            bits.append(f"ID {entry['id']}")
        if entry.get("audio"):
            bits.append("со звуком")
        if not entry.get("supported"):
            bits.append("не поддерживается рендерером")
        self.meta.set_text("  ·  ".join(bits))
        self.tags.set_text("  ·  ".join((entry.get("tags") or [])[:6]))
        self._load_thumb(entry.get("preview"), (PREVIEW_W, PREVIEW_H), self.preview)

    # ----- выбор и действия ---------------------------------------------

    def _on_selection_changed(self, flow) -> None:
        selected = flow.get_selected_children()
        entry = getattr(selected[0], "entry", None) if len(selected) == 1 else None
        self._selected = entry
        self._show_sidebar(entry)
        self._set_selection_enabled(entry is not None)
        if entry is None:
            self._props_ref = None
            self._clear_props("Выберите обои")
        else:
            self._load_props(entry)

    def _set_selection_enabled(self, enabled: bool) -> None:
        self.apply_button.set_sensitive(enabled)
        self.save_props_button.set_sensitive(enabled)
        self.delete_button.set_sensitive(enabled)

    def _update_buttons(self) -> None:
        self._set_selection_enabled(self._selected is not None)

    def apply_selected(self) -> None:
        entry = self._selected
        if entry is None:
            return
        display = self._display_code()
        ref = entry.get("ref") or entry.get("id")
        title = short(entry.get("title") or ref, 40)
        self._set_status(f"Применяю «{title}» на {display_label(display).lower()}…")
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
                self._set_status("Ошибка: " + "; ".join(f"{k}: {v}" for k, v in errors.items()))
            else:
                targets = ", ".join((result or {}).get("displays") or [])
                self._set_status(f"Применено: {title} → {targets}")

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
            self._set_status(str(exc) or "Не удалось удалить обои")
            return

        lines = [f"Папка: {plan.get('path')}"]
        if plan.get("displays"):
            lines.append("Сейчас показывается на: " + ", ".join(plan["displays"]) + " (будет снято).")
        if plan.get("steam_note"):
            lines.append(plan["steam_note"])

        dialog = self.alert_factory()
        dialog.set_message(f"Удалить «{title}» с диска?")
        dialog.set_detail("\n".join(lines))
        dialog.set_buttons(["Отмена", "Удалить"])
        dialog.set_cancel_button(0)
        dialog.set_default_button(0)

        def answered(dlg, result) -> None:
            try:
                choice = dlg.choose_finish(result)
            except GLib.Error:
                return  # диалог закрыт без ответа
            if choice != 1:
                return
            self._run_delete(ref, title)

        dialog.choose(self.window, None, answered)

    def _run_delete(self, ref: str, title: str) -> None:
        self._set_status(f"Удаляю «{title}»…")

        def work():
            return self._request("delete", ref=ref, confirm=True)

        def done(_result, error) -> None:
            if error is not None:
                self._set_status(error)
                return
            self._selected = None
            # Итог удаления показываем после перезагрузки библиотеки, иначе её статус его затрёт.
            self._status_after_load = f"Удалено: {title}"
            self.reload()

        run_background(work, done)

    # ----- предпросмотр ---------------------------------------------------

    def _visible_entries(self) -> list[dict[str, Any]]:
        """Обои в том порядке, в котором они показаны в сетке (с учётом поиска)."""
        result = []
        child = self.flow.get_child_at_index(0)
        index = 0
        while child is not None:
            if self._filter_card(child):
                result.append(child.entry)
            index += 1
            child = self.flow.get_child_at_index(index)
        return result

    def _select_entry(self, entry: dict[str, Any]) -> None:
        """Выделяет в сетке карточку с тем же ref, что у entry."""
        ref = entry.get("ref") or entry.get("id")
        child = self.flow.get_child_at_index(0)
        index = 0
        while child is not None:
            other = getattr(child, "entry", None)
            if other is not None and (other.get("ref") or other.get("id")) == ref:
                self.flow.select_child(child)
                return
            index += 1
            child = self.flow.get_child_at_index(index)

    def open_preview(self) -> None:
        """Пробел или клик по превью: полноэкранный просмотр текущих обоев."""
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

    # ----- скачать по ссылке ---------------------------------------------

    def download_by_link(self) -> None:
        """Спрашивает ссылку Workshop и передаёт её Steam (в фоне)."""

        def submit(text: str) -> None:
            from .workshop import open_workshop_item  # имя берётся при отправке, а не при открытии

            def done(result, error) -> None:
                if error is not None:
                    self._set_status(error)
                    return
                _ok, message = result
                self._set_status(message)

            run_background(lambda: open_workshop_item(text), done)

        self._link_window = open_link_window(self.window, submit)

    # ----- магазин -------------------------------------------------------

    def toggle_store(self) -> None:
        """Переключает окно между библиотекой и магазином Workshop."""
        if self._store_view is None:
            self._store_view = StoreView(self._set_status, self._on_store_installed)
            self._pages.add_named(self._store_view.root, "store")
        if self._store_visible:
            self._pages.set_visible_child_name("library")
            self._toolbar.set_visible(True)
            self.store_button.set_child(_button_child("Магазин", "folder-download-symbolic"))
            self._store_visible = False
        else:
            self._pages.set_visible_child_name("store")
            self._toolbar.set_visible(False)
            self.store_button.set_child(_button_child("Библиотека", "go-previous-symbolic"))
            self._store_visible = True
            self._store_view.show()

    # ----- общие настройки ----------------------------------------------

    def open_global_settings(self) -> None:
        """Открывает настройки один раз: повторный клик поднимает уже открытое окно."""
        existing = self._settings_window
        if existing is not None and existing.window.get_visible():
            existing.window.present()
            return

        def work():
            return self._request("get-global")

        def done(info, error) -> None:
            if error is not None:
                self._set_status(error)
                return
            self._settings_window = GlobalSettingsWindow(
                self.window, self._request, (info or {}).get("settings") or {},
                self._after_global_saved, on_steam_key=self._on_steam_key_changed,
            )
            self._settings_window.window.present()

        run_background(work, done)

    def _after_global_saved(self, _result: dict) -> None:
        self._set_status("Общие настройки сохранены и применены.")

    def _on_steam_key_changed(self) -> None:
        # Магазин, открытый сейчас, перечитывается с новым ключом; иначе он перечитается при показе.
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
    """Точка входа: открывает окно на GTK 4 или сообщает, почему не получилось."""
    if not available():
        print(f"Для окна на GTK нужен PyGObject и GTK 4: {GTK_ERROR}")
        return 1
    problem = display_problem()
    if problem:
        print(problem)
        return 1
    return GtkPicker(request).run()
