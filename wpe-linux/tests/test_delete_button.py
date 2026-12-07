import time
import unittest
from unittest import mock

import tkinter as tk


class DeleteButtonTest(unittest.TestCase):
    """The 'Удалить обои' button must reach the daemon, ask, and report the result."""

    def setUp(self):
        try:
            self.root_probe = tk.Tk()
        except tk.TclError as exc:  # no display: skip rather than fail
            self.skipTest(f"no display: {exc}")
        self.root_probe.destroy()

    def test_confirmed_delete_calls_daemon_and_updates_status(self):
        from wpe_linux import picker

        calls = []
        entry = {"ref": "workshop:111", "id": "111", "title": "Demo", "source": "workshop"}

        def request(cmd, **kwargs):
            calls.append((cmd, kwargs))
            if cmd == "list":
                return {"wallpapers": [entry], "missing": []}
            if cmd == "displays":
                return [{"name": "DP-1", "primary": True}]
            if cmd == "delete":
                if kwargs.get("confirm"):
                    return {"ref": "workshop:111", "title": "Demo", "path": "/x", "deleted": True}
                return {"ref": "workshop:111", "title": "Demo", "path": "/x", "displays": [],
                        "steam_note": "", "deleted": False}
            raise SystemExit("unsupported in this test")

        app = picker.PickerApp(request)
        # Дожидаемся начальной загрузки в фоне, чтобы её запросы не попали в журнал после удаления.
        for _ in range(500):
            app.root.update()
            if app._entries:  # загрузка применена; выбор восстанавливается в этом же шаге
                break
            time.sleep(0.01)
        for _ in range(20):  # дать фоновым запросам свойств выбора завершиться
            app.root.update()
            time.sleep(0.01)
        calls.clear()
        app._entries = [entry]
        app._shown = [entry]
        app._selected = 0

        done = []
        app._jobs.put = lambda item: done.append(item)  # capture the worker result
        with mock.patch("tkinter.messagebox.askyesno", return_value=True):
            app.delete_selected()
            for _ in range(200):
                app.root.update()
                if done:
                    break
                app.root.after(10)
                app.root.update()

        self.assertEqual([c for c, _ in calls if c == "delete"], ["delete", "delete"])
        deletes = [kwargs for cmd, kwargs in calls if cmd == "delete"]
        self.assertTrue(deletes[-1].get("confirm"))
        self.assertTrue(done and done[0][0] == "deleted")
        app.root.destroy()

    def test_declined_delete_does_not_delete(self):
        from wpe_linux import picker

        calls = []
        entry = {"ref": "workshop:111", "id": "111", "title": "Demo", "source": "workshop"}

        def request(cmd, **kwargs):
            calls.append((cmd, kwargs))
            if cmd == "list":
                return {"wallpapers": [entry], "missing": []}
            if cmd == "displays":
                return [{"name": "DP-1", "primary": True}]
            if cmd == "delete":
                return {"ref": "workshop:111", "title": "Demo", "path": "/x", "displays": [],
                        "steam_note": "", "deleted": False}
            raise SystemExit("unsupported in this test")

        app = picker.PickerApp(request)
        app.root.update()
        app._entries = [entry]
        app._shown = [entry]
        app._selected = 0
        with mock.patch("tkinter.messagebox.askyesno", return_value=False):
            app.delete_selected()
            app.root.update()
        self.assertFalse(any(kwargs.get("confirm") for c, kwargs in calls if c == "delete"))
        app.root.destroy()


if __name__ == "__main__":
    unittest.main()
