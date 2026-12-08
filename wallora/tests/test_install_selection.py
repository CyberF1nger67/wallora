"""Корневой install.sh: выбор компонентов и набор пакетов (проверка --dry-run).

Установщик лежит в родительском каталоге (wpe-render-scale/install.sh). Тесты
запускают его в --dry-run, поэтому ничего не ставится и не собирается.
Пропускаются, если install.sh не найден рядом.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import unittest
from pathlib import Path

INSTALLER = Path(__file__).resolve().parents[2] / "install.sh"


def run_installer(*args: str, family: str = "dnf", stdin: str = "") -> str:
    env = dict(os.environ, WPE_PKG_FAMILY=family, NO_COLOR="1")
    result = subprocess.run(
        ["bash", str(INSTALLER), "--dry-run", *args],
        input=stdin, capture_output=True, text=True, timeout=120, env=env,
    )
    if result.returncode != 0:
        raise AssertionError(f"install.sh завершился с кодом {result.returncode}:\n{result.stdout}\n{result.stderr}")
    return result.stdout + result.stderr


@unittest.skipUnless(INSTALLER.is_file() and shutil.which("bash"), "install.sh не найден рядом с проектом")
class ComponentSelectionTests(unittest.TestCase):
    def test_gtk_only_installs_gtk_and_no_engine_or_tk(self) -> None:
        out = run_installer("--components", "gtk")
        self.assertIn("gtk4 python3-gobject", out)
        self.assertNotIn("python3-tkinter", out)
        self.assertNotIn("cmake -S", out)  # движок не собирается
        self.assertIn("--no-picker-deps", out)  # пакеты окон не дублируются в обёртке

    def test_all_installs_everything(self) -> None:
        out = run_installer("--components", "all")
        self.assertIn("gtk4", out)
        self.assertNotIn("python3-tkinter", out)
        self.assertIn("cmake -S", out)
        self.assertIn("mpv-devel", out)

    def test_none_installs_wrapper_only(self) -> None:
        out = run_installer("--components", "none")
        self.assertNotIn("gtk4", out)
        self.assertNotIn("python3-tkinter", out)
        self.assertNotIn("cmake -S", out)
        self.assertIn("Устанавливаю wpe-linux", out)
        self.assertIn("Ни одно окно выбора не выбрано", out)

    def test_no_deps_skips_packages_but_keeps_plan(self) -> None:
        out = run_installer("--components", "gtk", "--no-deps")
        self.assertIn("Пакеты пропущены (--no-deps)", out)
        self.assertNotIn("dnf -y install", out)

    def test_apt_family_uses_debian_package_names(self) -> None:
        out = run_installer("--components", "gtk", family="apt")
        self.assertIn("gir1.2-gtk-4.0 python3-gi", out)
        self.assertNotIn("python3-tk ", out)
        self.assertNotIn("dnf -y install", out)

    def test_unknown_component_is_rejected(self) -> None:
        env = dict(os.environ, WPE_PKG_FAMILY="dnf")
        result = subprocess.run(["bash", str(INSTALLER), "--dry-run", "--components", "foo"],
                                capture_output=True, text=True, timeout=60, env=env)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Неизвестный компонент: foo", result.stderr)

    def test_interactive_menu_toggles_items(self) -> None:
        if shutil.which("script") is None:
            self.skipTest("нужна утилита script для псевдотерминала")
        cmd = f"WPE_PKG_FAMILY=dnf bash {INSTALLER} --dry-run"
        result = subprocess.run(["script", "-qfc", cmd, "/dev/null"], input="2\n\ny\n",
                                capture_output=True, text=True, timeout=120)
        text = result.stdout.replace("\r", "")
        self.assertIn("[ ] Окно выбора на GTK 4", text)  # пункт 2 выключен
        self.assertNotIn("Ставлю пакеты (dnf): gtk4", text)

    def test_tk_option_is_gone(self) -> None:
        env = dict(os.environ, WPE_PKG_FAMILY="dnf")
        result = subprocess.run(["bash", str(INSTALLER), "--dry-run", "--components", "tk"],
                                capture_output=True, text=True, timeout=60, env=env)
        self.assertNotEqual(result.returncode, 0)


if __name__ == "__main__":
    unittest.main()
