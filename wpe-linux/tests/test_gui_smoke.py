"""GUI smoke tests. They run only when tkinter and a display are available (e.g. under Xvfb)."""

import os
import unittest

try:
    import tkinter as tk
    HAVE_TK = True
except ImportError:  # pragma: no cover
    HAVE_TK = False


@unittest.skipUnless(HAVE_TK and os.environ.get("DISPLAY"), "needs tkinter and a display")
class WidgetSmokeTests(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.geometry("600x400+0+0")  # widgets must be mapped for clicks to reach them

    def tearDown(self):
        self.root.destroy()

    def test_switch_click_toggles_variable(self):
        from wpe_linux.widgets import Switch

        var = tk.BooleanVar(value=False)
        switch = Switch(self.root, var)
        switch.pack()
        self.root.update()
        switch.event_generate("<Button-1>", x=5, y=5)
        self.root.update()
        self.assertTrue(var.get())

    def test_chips_follow_their_variables(self):
        from wpe_linux.widgets import make_choice_chip, bind_choice_chips

        var = tk.StringVar(value="any")
        first = make_choice_chip(self.root, "Any", var, "any")
        second = make_choice_chip(self.root, "Scene", var, "scene")
        bind_choice_chips(var, [first, second])
        first.pack()
        second.pack()
        self.root.update()
        second.event_generate("<Button-1>", x=3, y=3)
        self.root.update()
        self.assertEqual(var.get(), "scene")
        self.assertTrue(second.is_on())
        self.assertFalse(first.is_on())

    def test_picker_builds_with_fake_daemon(self):
        from wpe_linux import picker

        def request(cmd, **kwargs):
            if cmd == "list":
                return {"wallpapers": [], "missing": []}
            if cmd == "displays":
                return [{"name": "DP-1", "primary": True}]
            raise SystemExit("unsupported in this test")

        app = picker.PickerApp(request)
        app.root.update()
        self.assertIsNotNone(app.canvas)
        app.toggle_store()
        app.root.update()
        app.toggle_store()
        app.root.update()
        app.root.destroy()

    def test_settings_dialogs_open(self):
        from wpe_linux import picker

        def request(cmd, **kwargs):
            if cmd == "list":
                return {"wallpapers": [], "missing": []}
            if cmd == "displays":
                return [{"name": "DP-1", "primary": True}]
            if cmd == "get-global":
                return {"settings": {"fps": 30, "volume": 80, "pause_on_fullscreen": True,
                                     "fullscreen_action": "pause", "pause_on_window": "none"}}
            raise SystemExit("unsupported in this test")

        app = picker.PickerApp(request)
        app.root.update()
        app.open_global_settings()  # regression: this handler used to be missing
        app.root.update()
        self.assertIn("global", app._dialogs)
        app.open_global_settings()  # a second click must reuse the open window
        app.root.update()
        self.assertEqual(len([k for k in app._dialogs if k == "global"]), 1)
        app.root.destroy()


if __name__ == "__main__":
    unittest.main()


@unittest.skipUnless(HAVE_TK and os.environ.get("DISPLAY"), "needs tkinter and a display")
class SelectPopupTests(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.geometry("600x400+0+0")
        self.values = ["Первый", "Второй", "Третий"]
        self.var = tk.StringVar(value=self.values[0])
        self.chosen = []
        from wpe_linux.widgets import Select

        self.select = Select(self.root, values=self.values, variable=self.var,
                             command=lambda: self.chosen.append(self.var.get()))
        self.select.pack(padx=20, pady=20)
        self.root.update()

    def tearDown(self):
        self.root.destroy()

    def _inside_window(self):
        x, y, w, h = self.select._popup_box
        rx, ry = self.root.winfo_rootx(), self.root.winfo_rooty()
        return (x >= rx and y >= ry and x + w <= rx + self.root.winfo_width()
                and y + h <= ry + self.root.winfo_height())

    def test_popup_is_a_child_of_the_window_not_a_separate_window(self):
        self.select._open()
        self.root.update()
        self.assertIsNotNone(self.select._popup)
        self.assertEqual(str(self.select._popup.winfo_toplevel()), str(self.root))
        self.assertEqual([w for w in self.root.winfo_children() if isinstance(w, tk.Toplevel)], [])

    def test_choosing_an_item_sets_value_and_runs_command(self):
        self.select._open()
        self.root.update()
        self.select._move(1)
        self.select._choose(self.select._highlight)
        self.root.update()
        self.assertEqual(self.var.get(), "Второй")
        self.assertEqual(self.chosen, ["Второй"])
        self.assertIsNone(self.select._popup)

    def test_closing_without_choice_keeps_value(self):
        self.select._open()
        self.root.update()
        self.select._close()
        self.root.update()
        self.assertEqual(self.var.get(), "Первый")
        self.assertEqual(self.chosen, [])

    def test_repeated_open_close_leaves_no_widgets_behind(self):
        before = len(self.root.winfo_children())
        for _ in range(10):
            self.select._open()
            self.root.update()
            self.select._close()
            self.root.update()
        self.assertEqual(len(self.root.winfo_children()), before)

    def test_long_labels_stay_inside_window(self):
        self.select.set_values([f"очень длинный пункт номер {i} " * 6 for i in range(3)])
        self.select._open()
        self.root.update()
        self.assertTrue(self._inside_window())
        self.select._close()

    def test_list_opens_upward_near_bottom_edge_and_stays_inside(self):
        self.select.pack_forget()
        self.select.place(x=20, y=self.root.winfo_height() - 60)
        self.root.update()
        self.select.set_values([f"Вариант {i}" for i in range(20)])
        self.select._open()
        self.root.update()
        self.assertIsNotNone(self.select._popup)
        self.assertTrue(self._inside_window())
        x, y, w, h = self.select._popup_box
        self.assertLess(y, self.select.winfo_rooty())  # выше поля

    def test_small_window_shows_fewer_rows_but_stays_inside(self):
        self.root.geometry("300x160+0+0")
        self.root.update()
        self.select.set_values([f"Вариант {i}" for i in range(30)])
        self.select._open()
        self.root.update()
        self.assertTrue(self._inside_window())
        self.assertLess(self.select._visible, self.select.MAX_ROWS)
        self.select._close()

    def test_escape_closes_list_without_closing_the_window(self):
        self.select._open()
        self.root.update()
        self.select.focus_force()
        self.root.update()
        self.select.event_generate("<Escape>")
        self.root.update()
        self.assertIsNone(self.select._popup)
        self.assertTrue(self.root.winfo_exists())

    def test_disabled_select_does_not_open(self):
        self.select.set_enabled(False)
        self.select._open()
        self.assertIsNone(self.select._popup)


@unittest.skipUnless(HAVE_TK and os.environ.get("DISPLAY"), "needs tkinter and a display")
class SteamSettingsPageTests(unittest.TestCase):
    def setUp(self):
        import tempfile
        from pathlib import Path
        from unittest import mock

        from wpe_linux import workshop_store as store

        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.cfg = Path(self._tmp.name) / "config.json"
        patcher = mock.patch.object(store.paths, "config_file", return_value=self.cfg)
        patcher.start()
        self.addCleanup(patcher.stop)
        env = mock.patch.dict(os.environ, {}, clear=False)
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("WPE_STEAM_API_KEY", None)
        self.store = store

        self.root = tk.Tk()
        self.root.geometry("1000x700+0+0")
        from wpe_linux import picker

        self.changed = []
        self.dialog = picker.GlobalSettingsDialog(
            self.root, lambda *a, **k: {}, {}, lambda *a, **k: None,
            on_steam_key=lambda: self.changed.append(True),
        )
        self.dialog._show(picker.STEAM_PAGE)
        self.root.update()

    def tearDown(self):
        self.root.destroy()

    def test_steam_page_is_listed_in_navigation(self):
        self.assertIn("steam", self.dialog._rows)

    def test_saving_a_valid_key_stores_it_and_shows_hint(self):
        key = "0123456789ABCDEF0123456789ABCDEF"
        self.dialog._steam_entry.set(key)
        self.dialog._steam_save()
        self.root.update()
        self.assertTrue(self.store.has_saved_key())
        self.assertEqual(self.store.api_key(), key)
        self.assertIn("CDEF", self.dialog._steam_state.cget("text"))
        self.assertEqual(self.changed, [True])
        self.assertEqual(self.dialog._steam_entry.get(), "")

    def test_bad_key_is_refused_and_not_saved(self):
        self.dialog._steam_entry.set("nope")
        self.dialog._steam_save()
        self.root.update()
        self.assertFalse(self.store.has_saved_key())
        self.assertIn("32", self.dialog._steam_note.cget("text"))
        self.assertEqual(self.changed, [])

    def test_removing_key_deletes_file(self):
        self.store.save_api_key("0123456789ABCDEF0123456789ABCDEF")
        self.dialog._steam_remove()
        self.root.update()
        self.assertFalse(self.store.has_saved_key())
        self.assertEqual(self.changed, [True])
