"""Магазин Workshop на GTK 4: фильтры слева, сетка карточек, пагинация.

Порт StoreView из picker.py. Запросы к Steam и загрузка миниатюр идут в фоне
(run_background), результат попадает в интерфейс через GLib.idle_add. Чипы
фильтров получают одинаковую ширину внутри группы, высоту CONTROL_H.
"""

from __future__ import annotations

from typing import Any, Callable

from . import theme
from . import workshop_store as store
from .gtk_common import (
    CARD_W,
    dropdown_from_strings,
    FILTER_W,
    GAP,
    GLib,
    Gdk,
    Gtk,
    Pango,
    THUMB_H,
    THUMB_POOL,
    cover_pixbuf,
    equal_controls,
    hairline,
    make_button,
    muted_label,
    run_background,
)

PAGE_SIZE = 24
INSTALL_CHECK_SECONDS = 10
CHIP_COLUMN_W = (FILTER_W - 44) // 2  # две таблетки в ряд внутри колонки фильтров
# Строка статуса всегда занимает это место, даже пустая: иначе карточка меняет высоту,
# когда появляется «Скачивается…», и кнопка «Скачать» съезжает вниз.
STATUS_H = 18

def _discover_installed() -> set[str]:
    from .steam import discover as discover_steam

    try:
        return set(discover_steam().installed)
    except Exception:
        return set()


class _Card:
    """Виджеты одной карточки Workshop и её состояние."""

    def __init__(self, item: dict[str, Any], box, picture, status, button) -> None:
        self.item = item
        self.box = box
        self.picture = picture
        self.status = status
        self.button = button
        self.installed = False
        self.pending = False

    def refresh(self) -> None:
        if self.installed:
            text, css = "✓ Уже в библиотеке", "good"
        elif self.pending:
            text, css = "Скачивается в Steam…", "accent"
        else:
            text, css = "", "muted"
        self.status.set_text(text)
        for name in ("good", "accent", "muted"):
            self.status.remove_css_class(name)
        self.status.add_css_class(css)
        self.button.set_label("В библиотеке" if self.installed else "Скачать")
        self.button.set_sensitive(not self.installed)


class StoreView:
    """Магазин Workshop внутри главного окна."""

    def __init__(self, on_status: Callable[[str], None], on_installed: Callable[[], None]) -> None:
        self._on_status = on_status
        self._on_installed = on_installed
        self._request_id = 0
        self._busy = False
        self._page = 1
        self._suspend_reload = False
        self._type_key = "any"
        self._installed: set[str] = set()
        self._pending: set[str] = set()
        self._cards: dict[str, _Card] = {}
        self._textures: dict[str, Any] = {}
        self._checker_id = 0
        self._sort_keys = [key for key, _label, _qt in store.SORTS]

        self.root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.root.append(self._build_top())
        self.root.append(self._build_body())
        self.root.append(hairline())
        self.root.append(self._build_pager())
        self.reload()

    # ----- сборка --------------------------------------------------------

    def _build_top(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        box.set_margin_start(26)
        box.set_margin_end(26)
        box.set_margin_top(18)
        box.set_margin_bottom(6)

        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        titles = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        titles.append(_label("Магазин Workshop", "brand"))
        titles.append(muted_label("Тысячи обоев из Steam"))
        row.append(titles)
        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        row.append(spacer)

        self.search = Gtk.SearchEntry(placeholder_text="Поиск в Workshop…")
        self.search.set_size_request(240, -1)
        self.search.connect("activate", lambda _e: self.reload())
        row.append(self.search)

        labels = [label for _key, label, _qt in store.SORTS]
        self.sort = dropdown_from_strings(labels)
        self.sort.set_size_request(230, -1)
        self.sort.connect("notify::selected", lambda _d, _p: self.reload())
        row.append(self.sort)

        find = make_button("Найти", "primary")
        find.connect("clicked", lambda _b: self.reload())
        row.append(find)
        box.append(row)

        self.status = muted_label("", wrap=True)
        box.append(self.status)
        return box

    def _build_body(self) -> Gtk.Widget:
        body = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        body.set_vexpand(True)

        # EXTERNAL, а не NEVER: при NEVER окно прокрутки растёт вслед за самым
        # широким содержимым (крупный шрифт, длинные подписи) и панель «разъезжается».
        # Здесь ширина остаётся ровно FILTER_W, лишнее обрезается.
        filters = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.EXTERNAL)
        filters.set_propagate_natural_width(False)
        filters.set_hexpand(False)
        filters.set_size_request(FILTER_W, -1)
        filters.set_margin_start(12)
        filters.set_margin_top(10)
        filters.set_margin_bottom(10)
        filters.set_child(self._build_filters())
        body.append(filters)
        body.append(hairline_vertical())

        self.stack = Gtk.Stack()
        self.stack.set_hexpand(True)
        self.stack.set_vexpand(True)
        self.flow = Gtk.FlowBox()
        self.flow.set_valign(Gtk.Align.START)
        self.flow.set_selection_mode(Gtk.SelectionMode.NONE)
        self.flow.set_homogeneous(False)
        self.flow.set_min_children_per_line(1)
        self.flow.set_max_children_per_line(30)
        self.flow.set_column_spacing(GAP // 2)
        self.flow.set_row_spacing(GAP // 2)
        self.flow.set_margin_start(GAP // 2)
        self.flow.set_margin_top(GAP // 2)
        self.flow.set_margin_end(GAP // 2)
        results = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        results.set_child(self.flow)
        self.stack.add_named(results, "items")
        self.empty = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.empty.set_valign(Gtk.Align.CENTER)
        self.empty.set_halign(Gtk.Align.CENTER)
        self.empty_title = _label("", "heading")
        self.empty_text = muted_label("", wrap=True)
        self.empty_text.set_justify(Gtk.Justification.CENTER)
        self.empty.append(self.empty_title)
        self.empty.append(self.empty_text)
        self.stack.add_named(self.empty, "empty")
        self.stack.set_margin_end(12)
        self.stack.set_margin_top(10)
        self.stack.set_margin_bottom(10)
        body.append(self.stack)
        return body

    def _build_filters(self) -> Gtk.Widget:
        panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        panel.set_margin_start(8)
        panel.set_margin_end(14)  # запас под полосу прокрутки
        panel.set_margin_top(4)
        panel.append(_label("Фильтры", "heading"))

        panel.append(_section("Тип"))
        self._type_buttons: list[tuple[str, Gtk.ToggleButton]] = []
        grid = _grid()
        first = None
        for index, (key, label, _tag) in enumerate(store.TYPE_TAGS):
            button = _chip(label)
            if first is None:
                first = button
            else:
                button.set_group(first)
            button.set_active(key == self._type_key)
            button.connect("toggled", self._on_type_toggled, key)
            grid.attach(button, index % 2, index // 2, 1, 1)
            self._type_buttons.append((key, button))
        equal_controls([b for _k, b in self._type_buttons], limit=CHIP_COLUMN_W)
        panel.append(grid)

        panel.append(_section("Период"))
        self.period = dropdown_from_strings([label for _k, label, _d in store.PERIODS])
        self.period.connect("notify::selected", lambda _d, _p: self.reload())
        self.period.set_hexpand(True)
        panel.append(self.period)

        panel.append(_section("Жанры"))
        self._genre_buttons: dict[str, Gtk.ToggleButton] = {}
        grid = _grid()
        for index, genre in enumerate(store.GENRE_TAGS):
            button = _chip(genre)
            button.connect("toggled", self._on_genre_toggled)
            grid.attach(button, index % 2, index // 2, 1, 1)
            self._genre_buttons[genre] = button
        equal_controls(list(self._genre_buttons.values()), limit=CHIP_COLUMN_W)
        panel.append(grid)

        panel.append(_section("Содержимое"))
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        row.set_valign(Gtk.Align.CENTER)
        row.set_size_request(-1, 36)
        row.append(_label("Скрыть 18+"))
        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        row.append(spacer)
        self.mature = Gtk.Switch()
        self.mature.set_valign(Gtk.Align.CENTER)
        self.mature.connect("notify::active", lambda _s, _p: self.reload())
        row.append(self.mature)
        panel.append(row)

        reset = make_button("Сбросить фильтры", "ghost")
        reset.set_margin_top(14)
        reset.connect("clicked", lambda _b: self._reset_filters())
        panel.append(reset)
        return panel

    def _build_pager(self) -> Gtk.Widget:
        bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        bar.set_margin_start(26)
        bar.set_margin_end(26)
        bar.set_margin_top(12)
        bar.set_margin_bottom(12)
        self.prev_button = make_button("Назад", icon="go-previous-symbolic")
        self.prev_button.connect("clicked", lambda _b: self._turn(-1))
        self.next_button = make_button("Дальше", icon="go-next-symbolic")
        self.next_button.connect("clicked", lambda _b: self._turn(1))
        equal_controls([self.prev_button, self.next_button], limit=None)
        bar.append(self.prev_button)
        self.page_label = muted_label("")
        bar.append(self.page_label)
        bar.append(self.next_button)
        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        bar.append(spacer)
        key_button = make_button("Ключ Steam", "ghost")
        key_button.connect("clicked", lambda _b: self.open_key_dialog())
        bar.append(key_button)
        return bar

    # ----- фильтры ------------------------------------------------------

    def _on_type_toggled(self, button: Gtk.ToggleButton, key: str) -> None:
        if button.get_active() and key != self._type_key:
            self._type_key = key
            self.reload()

    def _on_genre_toggled(self, _button) -> None:
        if not self._suspend_reload:
            self.reload()

    def _reset_filters(self) -> None:
        self._suspend_reload = True
        try:
            self._type_key = "any"
            for key, button in self._type_buttons:
                button.set_active(key == "any")
            for button in self._genre_buttons.values():
                button.set_active(False)
            self.period.set_selected(0)
            self.mature.set_active(False)
        finally:
            self._suspend_reload = False
        self.reload()

    def _filters(self) -> dict[str, Any]:
        tag = next((t for k, _l, t in store.TYPE_TAGS if k == self._type_key), None)
        genres = [g for g, button in self._genre_buttons.items() if button.get_active()]
        index = self.period.get_selected()
        days = store.PERIODS[index][2] if index < len(store.PERIODS) else None
        return {
            "type_tag": tag,
            "genres": genres,
            "exclude_mature": bool(self.mature.get_active()),
            "days": days,
        }

    # ----- данные -------------------------------------------------------

    def reload(self) -> None:
        self._page = 1
        self._load()

    def show(self) -> None:
        self.reload()

    def _turn(self, delta: int) -> None:
        if self._busy or self._page + delta < 1:
            return
        self._page += delta
        self._load()

    def _load(self) -> None:
        key = store.api_key()
        self._request_id += 1
        request_id = self._request_id
        if not key:
            self._show_empty(
                "Нужен ключ Steam Web API",
                "Добавьте свой ключ в «Настройки → Steam» или нажмите «Ключ Steam» внизу. "
                "Получить его можно на steamcommunity.com/dev/apikey.",
            )
            self.status.set_text(
                "Без ключа Steam Web API магазин недоступен. Добавьте ключ в «Настройки → Steam»."
            )
            self._update_pager(0)
            return

        sort = self._sort_keys[self.sort.get_selected()] if self._sort_keys else "trend"
        search = self.search.get_text()
        filters = self._filters()
        page = self._page
        self._busy = True
        self.status.set_text("Загрузка…")
        self.page_label.set_text(f"Страница {page}")

        def work() -> tuple[list[dict[str, Any]], set[str]]:
            items = store.fetch_page(key, search, sort, page, **filters)
            return items, _discover_installed()

        def done(result, error) -> None:
            if request_id != self._request_id:
                return  # ответ на устаревший запрос
            self._busy = False
            if error is not None:
                self.status.set_text(error)
                self._update_pager(0)
                return
            items, installed = result
            self._installed = installed
            self._render(items)
            self.status.set_text(f"Найдено: {len(items)} на этой странице")
            self._update_pager(len(items))

        run_background(work, done)

    def _update_pager(self, count: int) -> None:
        self.next_button.set_sensitive(count >= PAGE_SIZE)
        self.prev_button.set_sensitive(self._page > 1)

    def _show_empty(self, title: str, subtitle: str = "") -> None:
        self._cards.clear()
        self._clear_flow()
        self.empty_title.set_text(title)
        self.empty_text.set_text(subtitle)
        self.empty_text.set_visible(bool(subtitle))
        self.stack.set_visible_child_name("empty")

    def _clear_flow(self) -> None:
        child = self.flow.get_first_child()
        while child is not None:
            following = child.get_next_sibling()
            self.flow.remove(child)
            child = following

    def _render(self, items: list[dict[str, Any]]) -> None:
        if not items:
            self._show_empty("Ничего не найдено", "Попробуйте изменить запрос или снять фильтры.")
            return
        self._cards.clear()
        self._clear_flow()
        for item in items:
            card = self._make_card(item)
            self._cards[item["id"]] = card
            child = Gtk.FlowBoxChild()
            child.set_child(card.box)
            child.set_halign(Gtk.Align.START)
            self.flow.append(child)
            card.installed = item["id"] in self._installed
            card.pending = item["id"] in self._pending
            card.refresh()
            cached = self._textures.get(item["id"])
            if cached is not None:
                card.picture.set_paintable(cached)
        self.stack.set_visible_child_name("items")
        self._load_thumbnails(items, self._request_id)

    def _make_card(self, item: dict[str, Any]) -> _Card:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        box.set_size_request(CARD_W, -1)
        box.set_halign(Gtk.Align.START)
        box.set_margin_start(2)
        box.set_margin_end(2)

        picture = Gtk.Picture()
        picture.set_content_fit(Gtk.ContentFit.COVER)
        picture.set_can_shrink(True)
        picture.set_size_request(CARD_W - 4, THUMB_H - 4)
        picture.add_css_class("thumb")
        picture.add_css_class("store-thumb")  # обводка картинки в магазине (см. css_text)
        box.append(picture)

        # Кнопка сразу под картинкой: так она ближе к обоям, а подписи идут ниже.
        item_id = item["id"]
        button = make_button("Скачать")
        button.add_css_class("card-download")
        button.set_margin_top(6)
        button.set_size_request(CARD_W - 4, theme.CONTROL_H)
        button.connect("clicked", lambda _b: self._download(item_id))
        box.append(button)

        title = item.get("title") or "Без названия"
        title_label = _label(title, "card-title")
        title_label.set_ellipsize(Pango.EllipsizeMode.END)
        title_label.set_max_width_chars(26)
        title_label.set_margin_top(8)
        box.append(title_label)

        bits = [f"{int(item.get('subscriptions') or 0):,} подписок".replace(",", " ")]
        if item.get("tags"):
            bits.append(" · ".join(item["tags"][:2]))
        meta = muted_label("  ·  ".join(bits))
        meta.set_ellipsize(Pango.EllipsizeMode.END)
        box.append(meta)

        status = muted_label("")
        status.set_single_line_mode(True)
        status.set_ellipsize(Pango.EllipsizeMode.END)
        status.set_size_request(-1, STATUS_H)
        box.append(status)
        return _Card(item, box, picture, status, button)

    def _load_thumbnails(self, items: list[dict[str, Any]], request_id: int) -> None:
        size = (CARD_W - 4, THUMB_H - 4)
        for item in items:
            item_id = item["id"]
            if item_id in self._textures:
                continue

            def work(item=item):
                path = store.fetch_preview(item)
                return cover_pixbuf(str(path), size) if path else None

            def done(pixbuf, _error, item_id=item_id) -> None:
                if request_id != self._request_id or pixbuf is None:
                    return
                texture = Gdk.Texture.new_for_pixbuf(pixbuf)
                self._textures[item_id] = texture
                card = self._cards.get(item_id)
                if card is not None:
                    card.picture.set_paintable(texture)

            run_background(work, done, executor=THUMB_POOL)

    # ----- загрузка и установка -----------------------------------------

    def _download(self, item_id: str) -> None:
        from .workshop import open_workshop_item

        def done(result, error) -> None:
            if error is not None:
                self._on_status(error)
                return
            ok, message = result
            self._on_status(message)
            card = self._cards.get(item_id)
            if ok and item_id not in self._installed:
                self._pending.add(item_id)
                if card is not None:
                    card.pending = True
                    card.refresh()
                self._start_checker()

        run_background(lambda: open_workshop_item(item_id), done)

    def _start_checker(self) -> None:
        if self._checker_id:
            return
        self._checker_id = GLib.timeout_add_seconds(INSTALL_CHECK_SECONDS, self._check_installed)

    def _check_installed(self) -> bool:
        if not self._pending:
            self._checker_id = 0
            return False

        def done(installed, _error) -> None:
            if not installed:
                return
            finished = self._pending & installed
            for item_id in finished:
                self._pending.discard(item_id)
                self._installed.add(item_id)
                card = self._cards.get(item_id)
                if card is not None:
                    card.pending = False
                    card.installed = True
                    card.refresh()
            if finished:
                self._on_installed()

        run_background(_discover_installed, done)
        return True

    # ----- ключ Steam ---------------------------------------------------

    def open_key_dialog(self) -> None:
        from .gtk_dialogs import open_key_window

        open_key_window(self.root, self.reload)

    def discard(self) -> None:
        """Останавливает таймеры, когда окно закрывают."""
        if self._checker_id:
            GLib.source_remove(self._checker_id)
            self._checker_id = 0


def _label(text: str, css: str | None = None) -> Gtk.Label:
    label = Gtk.Label(label=text, xalign=0)
    if css:
        label.add_css_class(css)
    return label


def _section(title: str) -> Gtk.Widget:
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=7)
    box.set_margin_top(14)
    box.set_margin_bottom(7)
    box.append(hairline())
    label = Gtk.Label(label=title.upper(), xalign=0)
    label.add_css_class("section")
    label.set_margin_top(8)
    box.append(label)
    return box


def _grid() -> Gtk.Grid:
    grid = Gtk.Grid()
    grid.set_row_spacing(6)
    grid.set_column_spacing(6)
    grid.set_column_homogeneous(True)
    return grid


def _chip(text: str) -> Gtk.ToggleButton:
    button = Gtk.ToggleButton(label=text)
    button.add_css_class("chip")
    label = button.get_child()
    if isinstance(label, Gtk.Label):  # без этого подпись не даёт кнопке стать уже
        label.set_ellipsize(Pango.EllipsizeMode.END)
        label.set_max_width_chars(1)
    button.set_tooltip_text(text)
    return button


def hairline_vertical() -> Gtk.Widget:
    line = Gtk.Box()
    line.add_css_class("hairline")
    line.set_size_request(1, -1)
    return line
