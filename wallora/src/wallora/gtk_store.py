"""Workshop store on GTK 4: filters on the left, card grid, paging.

The Workshop store. Requests to Steam and thumbnail loading run in the background
(run_background_checked); results reach the UI through GLib.idle_add. Filter chips
get the same width within a group, height CONTROL_H.
"""

from __future__ import annotations
from .i18n import tr

import time
from typing import Any, Callable

from . import theme
from . import workshop_store as store
from .gtk_store_widgets import StoreCard, hairline_vertical, make_chip, make_grid, make_label, make_section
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
    run_background_checked,
)

PAGE_SIZE = 24
INSTALL_CHECK_SECONDS = 10
# After this long without the item appearing, the user has most likely not subscribed: stop polling.
PENDING_TIMEOUT_SECONDS = 30 * 60
CHIP_COLUMN_W = (FILTER_W - 44) // 2  # two chips in a row inside the filter column
# The status row always takes this space, even when empty: otherwise the card changes height
# when "Downloading..." appears, and the Download button moves down.
STATUS_H = 18
# Pager sizes are fixed, not measured: equal_controls() measures before the theme CSS is
# applied, so the arrows and the field could come out with different sizes.
PAGER_ENTRY_W = 76


class StoreView:
    """Workshop store inside the main window."""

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
        self._pending_since: dict[str, float] = {}
        self._cards: dict[str, StoreCard] = {}
        self._textures: dict[str, Any] = {}
        self._checker_id = 0
        self._sort_keys = [key for key, make_label, _qt in store.SORTS]

        self.root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.root.append(self._build_top())
        self.root.append(self._build_body())
        self.root.append(hairline())
        self.root.append(self._build_pager())
        self.reload()

    # ----- building ------------------------------------------------------

    def _build_top(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        box.set_margin_start(26)
        box.set_margin_end(26)
        box.set_margin_top(18)
        box.set_margin_bottom(6)

        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        titles = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        titles.append(make_label(tr("Магазин Workshop"), "brand"))
        titles.append(muted_label(tr("Тысячи обоев из Steam")))
        row.append(titles)
        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        row.append(spacer)

        self.search = Gtk.SearchEntry(placeholder_text=tr("Поиск в Workshop…"))
        self.search.set_size_request(240, -1)
        self.search.connect("activate", lambda _e: self.reload())
        row.append(self.search)

        labels = [label for _key, label, _qt in store.SORTS]
        self.sort = dropdown_from_strings(labels)
        self.sort.set_size_request(230, -1)
        self.sort.connect("notify::selected", lambda _d, _p: self.reload())
        row.append(self.sort)

        find = make_button(tr("Найти"), "primary")
        find.connect("clicked", lambda _b: self.reload())
        row.append(find)
        box.append(row)

        self.status = muted_label("", wrap=True)
        box.append(self.status)
        return box

    def _build_body(self) -> Gtk.Widget:
        body = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        body.set_vexpand(True)

        # EXTERNAL, not NEVER: with NEVER the scrolled window grows along with the widest
        # content (large font, long labels) and the panel drifts apart.
        # Here the width stays exactly FILTER_W; the excess is clipped.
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
        self.empty_title = make_label("", "heading")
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
        panel.set_margin_end(14)  # room for the scrollbar
        panel.set_margin_top(4)
        panel.append(make_label(tr("Фильтры"), "heading"))

        panel.append(make_section(tr("Тип")))
        self._type_buttons: list[tuple[str, Gtk.ToggleButton]] = []
        grid = make_grid()
        first = None
        for index, (key, label, _tag) in enumerate(store.TYPE_TAGS):
            button = make_chip(label)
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

        panel.append(make_section(tr("Период")))
        self.period = dropdown_from_strings([label for _k, label, _d in store.PERIODS])
        self.period.connect("notify::selected", lambda _d, _p: self.reload())
        self.period.set_hexpand(True)
        panel.append(self.period)

        panel.append(make_section(tr("Жанры")))
        self._genre_buttons: dict[str, Gtk.ToggleButton] = {}
        grid = make_grid()
        for index, genre in enumerate(store.GENRE_TAGS):
            button = make_chip(genre)
            button.connect("toggled", self._on_genre_toggled)
            grid.attach(button, index % 2, index // 2, 1, 1)
            self._genre_buttons[genre] = button
        equal_controls(list(self._genre_buttons.values()), limit=CHIP_COLUMN_W)
        panel.append(grid)

        panel.append(make_section(tr("Содержимое")))
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        row.set_valign(Gtk.Align.CENTER)
        row.set_size_request(-1, 36)
        row.append(make_label(tr("Скрыть 18+")))
        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        row.append(spacer)
        self.mature = Gtk.Switch()
        self.mature.set_valign(Gtk.Align.CENTER)
        self.mature.connect("notify::active", lambda _s, _p: self.reload())
        row.append(self.mature)
        panel.append(row)

        reset = make_button(tr("Сбросить фильтры"), "ghost")
        reset.set_margin_top(14)
        reset.connect("clicked", lambda _b: self._reset_filters())
        panel.append(reset)
        return panel

    def _build_pager(self) -> Gtk.Widget:
        # CenterBox keeps the controls in the middle of the bar; the Steam key button
        # sits at the end and does not push them off-centre.
        bar = Gtk.CenterBox()
        bar.set_margin_start(26)
        bar.set_margin_end(26)
        bar.set_margin_top(12)
        bar.set_margin_bottom(12)

        self.prev_button = self._pager_arrow("go-previous-symbolic", tr("Назад"))
        self.prev_button.connect("clicked", lambda _b: self._turn(-1))
        self.next_button = self._pager_arrow("go-next-symbolic", tr("Дальше"))
        self.next_button.connect("clicked", lambda _b: self._turn(1))

        self.page_entry = Gtk.Entry()
        self.page_entry.add_css_class("pager-field")
        self.page_entry.set_size_request(PAGER_ENTRY_W, theme.CONTROL_H)
        self.page_entry.set_width_chars(4)
        self.page_entry.set_max_width_chars(5)
        self.page_entry.set_alignment(0.5)
        self.page_entry.set_input_purpose(Gtk.InputPurpose.DIGITS)
        self.page_entry.set_valign(Gtk.Align.CENTER)
        self.page_entry.set_tooltip_text(tr("Введите номер страницы и нажмите Enter"))
        self.page_entry.connect("activate", lambda _e: self._go_to_entered_page())

        page_label = muted_label(tr("Страница"))
        page_label.set_valign(Gtk.Align.CENTER)
        middle = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=theme.BUTTON_GAP)
        middle.set_valign(Gtk.Align.CENTER)
        middle.append(self.prev_button)
        middle.append(page_label)
        middle.append(self.page_entry)
        middle.append(self.next_button)
        bar.set_center_widget(middle)

        key_button = make_button(tr("Ключ Steam"), "ghost")
        key_button.connect("clicked", lambda _b: self.open_key_dialog())
        bar.set_end_widget(key_button)
        return bar

    @staticmethod
    def _pager_arrow(icon: str, tooltip: str) -> Gtk.Button:
        button = Gtk.Button.new_from_icon_name(icon)
        button.add_css_class("pager-arrow")
        button.set_size_request(theme.CONTROL_H, theme.CONTROL_H)
        button.set_tooltip_text(tooltip)
        button.set_valign(Gtk.Align.CENTER)
        return button

    # ----- filters -----------------------------------------------------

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
        genres = [g for g, button in self._genre_buttons.items() if button.get_active()]
        index = self.period.get_selected()
        period_key = store.PERIODS[index][0] if index < len(store.PERIODS) else "all"
        return store.build_filters(self._type_key, genres, period_key, self.mature.get_active())

    # ----- data --------------------------------------------------------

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

    def _go_to_entered_page(self) -> None:
        """Jump to the page number typed in the pager field."""
        text = self.page_entry.get_text().strip()
        try:
            target = int(text)
        except ValueError:
            target = 0
        if self._busy or target < 1 or target == self._page:
            self.page_entry.set_text(str(self._page))  # not a valid jump: restore the number
            return
        self._page = target
        self._load()

    def _load(self) -> None:
        self.page_entry.set_text(str(self._page))
        key = store.api_key()
        self._request_id += 1
        request_id = self._request_id
        if not key:
            self._show_empty(store.NEED_KEY_TITLE, store.NEED_KEY_HINT)
            self.status.set_text(store.NEED_KEY_STATUS)
            self._update_pager(0)
            return

        sort = self._sort_keys[self.sort.get_selected()] if self._sort_keys else "trend"
        search = self.search.get_text()
        filters = self._filters()
        page = self._page
        self._busy = True
        self.status.set_text(tr("Загрузка…"))

        def work() -> tuple[list[dict[str, Any]], set[str]]:
            items = store.fetch_page(key, search, sort, page, **filters)
            return items, store.installed_item_ids()

        def done(result) -> None:
            if request_id != self._request_id:
                return  # response to a stale request
            self._busy = False
            items, installed = result
            self._installed = installed
            self._render(items)
            self.status.set_text(f"{tr('Найдено: ')}{len(items)}{tr(' на этой странице')}")
            self._update_pager(len(items))

        def failed(error: str) -> None:
            if request_id != self._request_id:
                return
            self._busy = False
            self.status.set_text(error)
            self._update_pager(0)

        run_background_checked(work, done, failed)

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
            self._show_empty(tr("Ничего не найдено"), tr("Попробуйте изменить запрос или снять фильтры."))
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

    def _make_card(self, item: dict[str, Any]) -> StoreCard:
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
        picture.add_css_class("store-thumb")  # picture outline in the store (see css_text)
        box.append(picture)

        # The button sits right under the picture, closer to the wallpaper; labels go below.
        item_id = item["id"]
        button = make_button(tr("Скачать"))
        button.add_css_class("card-download")
        button.set_margin_top(6)
        button.set_size_request(CARD_W - 4, theme.CONTROL_H)
        button.connect("clicked", lambda _b: self._download(item_id))
        box.append(button)

        title = item.get("title") or tr("Без названия")
        title_label = make_label(title, "card-title")
        title_label.set_ellipsize(Pango.EllipsizeMode.END)
        title_label.set_max_width_chars(26)
        title_label.set_margin_top(8)
        box.append(title_label)

        bits = [f"{int(item.get('subscriptions') or 0):,}{tr(' подписок')}".replace(",", " ")]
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
        return StoreCard(item, box, picture, status, button)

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

    # ----- download and install -----------------------------------------

    def _download(self, item_id: str) -> None:
        from .workshop import open_workshop_item

        def done(result) -> None:
            ok, message = result
            self._on_status(message)
            card = self._cards.get(item_id)
            if ok and item_id not in self._installed:
                self._pending.add(item_id)
                self._pending_since[item_id] = time.monotonic()
                if card is not None:
                    card.pending = True
                    card.refresh()
                self._start_checker()

        run_background_checked(lambda: open_workshop_item(item_id), done, self._on_status)

    def _start_checker(self) -> None:
        if self._checker_id:
            return
        self._checker_id = GLib.timeout_add_seconds(INSTALL_CHECK_SECONDS, self._check_installed)

    def _forget_pending(self, item_id: str) -> None:
        """Takes an item out of the pending set and resets its card."""
        self._pending.discard(item_id)
        self._pending_since.pop(item_id, None)
        card = self._cards.get(item_id)
        if card is not None:
            card.pending = False
            card.refresh()

    def _expire_pending(self) -> None:
        """Gives up on items that never showed up in the library."""
        now = time.monotonic()
        for item_id in list(self._pending):
            if now - self._pending_since.get(item_id, now) < PENDING_TIMEOUT_SECONDS:
                continue
            self._forget_pending(item_id)
            self._on_status(tr("Не дождался установки {id}. Нажмите «Скачать» ещё раз, когда подпишетесь.").format(id=item_id))

    def _check_installed(self) -> bool:
        self._expire_pending()
        if not self._pending:
            self._checker_id = 0
            return False

        def done(installed, _error) -> None:
            if not installed:
                return
            finished = self._pending & installed
            for item_id in finished:
                self._forget_pending(item_id)
                self._installed.add(item_id)
                card = self._cards.get(item_id)
                if card is not None:
                    card.installed = True
                    card.refresh()
            if finished:
                self._on_installed()

        run_background(store.installed_item_ids, done)
        return True

    # ----- Steam key ---------------------------------------------------

    def open_key_dialog(self) -> None:
        from .gtk_steam import open_key_window

        open_key_window(self.root, self.reload)

    def discard(self) -> None:
        """Stops the timers when the window is closed."""
        if self._checker_id:
            GLib.source_remove(self._checker_id)
            self._checker_id = 0


