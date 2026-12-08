# wpe-render-scale

**Wallpaper Engine live wallpapers on Linux.** Take your library from Steam and the Workshop, show it on your desktop, and control everything from the terminal or a graphical picker.

This project is not affiliated with Valve, Steam, or Wallpaper Engine. You need a Wallpaper Engine license on Steam to use the wallpapers.

Русская версия: [README.md](README.md).

---

## Features

- **Steam and Workshop library.** Finds installed and subscribed wallpapers, shows previews, descriptions, and properties.
- **Multiple monitors.** Each monitor gets its own render process and its own settings. Any setting can be overridden for a single display.
- **GTK 4 picker.** A wallpaper grid with search, a details card, per-wallpaper properties, and global settings.
- **Resource saving.** Pause on fullscreen windows, screen lock, idle time, battery power, or an open regular window. Frame rate, render scale, and texture quality are adjustable.
- **Presets.** `performance`, `balanced`, and `quality`, applied with one command.
- **Render scale** from 0.25 to 1.0: less VRAM and GPU load at the cost of sharpness.
- **Workshop shortcut.** `wpe-linux get` opens a wallpaper in Steam so you can subscribe and download it.
- **Diagnostics.** `wpe-linux doctor` checks the environment and points out what is wrong.

## Supported desktops

| Desktop | How it works |
|---|---|
| KDE Plasma (Wayland) | native Wayland layer surfaces (`layer-shell`); KDE desktop icons over the wallpaper are experimental |
| Niri and wlroots compositors | native Wayland layer surfaces (`layer-shell`) |
| GNOME (Wayland) | XWayland: the render window is turned into a background window by `wpe-x11-helper`; desktop icons come from the Desktop Icons NG extension |
| X11 | the renderer paints directly onto the root window |

The main build target is Fedora: engine build dependencies are only mapped for dnf. The installer sets up the other packages on Debian and Ubuntu (GTK 4, Python), but the engine build there has to be prepared by hand, see [INSTALL.md](INSTALL.md).

## Quick start

The shortest path is a single script:

```bash
./install.sh --render-scale 0.75 --start
```

The script asks which components to install, installs system packages (`dnf` or `apt`), builds the engine, installs the `wpe-linux` wrapper, writes the settings, and with `--start` launches the background daemon.

Without prompts:

```bash
./install.sh --yes                        # defaults
./install.sh --components gtk,engine      # pick components
./install.sh --components gtk --dry-run   # preview without installing
```

Step-by-step installation, manual builds, and troubleshooting are described in [INSTALL.md](INSTALL.md) (Russian).

## Usage

Open the wallpaper picker:

```bash
wpe-linux picker
```

Common commands:

```bash
wpe-linux list                  # wallpapers from Steam and the Workshop
wpe-linux displays              # connected monitors
wpe-linux apply <wallpaper> --display DP-1
wpe-linux auto                  # random supported wallpaper on each monitor
wpe-linux preset balanced       # performance | balanced | quality
wpe-linux fps 30
wpe-linux set render_scale 0.75
wpe-linux pause / resume
wpe-linux status
wpe-linux doctor
```

Full list: `wpe-linux --help`.

## Settings

Most settings can be changed globally (`wpe-linux set <name> <value>`) or for a single monitor. The main ones:

| Setting | What it does |
|---|---|
| `fps` | frame-rate limit |
| `render_scale` | render scale, 0.25–1.0 |
| `texture_quality`, `texture_filter` | texture quality and filtering |
| `transcode_video` | re-encode video to the monitor's resolution |
| `pause_on_fullscreen`, `pause_on_lock`, `pause_on_idle` | when to pause |
| `pause_on_battery`, `battery_action`, `battery_fps` | behavior on battery |
| `low_priority` | run the render process at lower priority |
| `volume`, `muted`, `audio_reactive` | wallpaper audio |
| `backend`, `layer` | display backend; chosen automatically by default |

The config file is `~/.config/wpe-linux/config.json` (respecting `XDG_CONFIG_HOME`) and is created on first run. Set `WPE_CONFIG` to use another file. State lives in `~/.local/state/wpe-linux`, cache in `~/.cache/wpe-linux`.

## How it works

```
 CLI (wpe-linux) ──┐
 GTK picker ───────┼──► control socket (JSON) ──► daemon
 GNOME extension ──┘                               │
                       ┌───────────────────────────┼───────────────┐
                       ▼                           ▼               ▼
               renderer, monitor 1         renderer, monitor 2   …
               (linux-wallpaperengine)     (linux-wallpaperengine)
                       │
                       ▼
              backend: layer-shell | x11-desktop | x11-root
```

- **The daemon** keeps one render process per monitor, restarts crashed ones, and tracks monitor hotplug and fullscreen windows.
- **The engine** is [linux-wallpaperengine](https://github.com/Almamu/linux-wallpaperengine), vendored in `engine-src/` at commit `a0ddce5`. The local change (the `--render-scale` flag) lives in `patches/` and is applied by `patches/apply.sh`, which the installer calls. `engine-src/` itself stays a clean upstream copy.
- **The protocol** between the CLI, the windows, and the daemon is defined by one table in `protocol.py`. Settings are defined by one registry in `options.py`, so adding a setting is one line.

## Repository layout

| Path | Contents |
|---|---|
| `wpe-linux/src/wpe_linux/` | Python package: daemon, CLI, GTK windows, engine, backends |
| `wpe-linux/tests/` | tests (`unittest`) |
| `wpe-linux/scripts/` | engine build, service install, test runner |
| `wpe-linux/native/` | `wpe-x11-helper` (C) |
| `wpe-linux/gnome_extension/` | GNOME extension for desktop icons |
| `engine-src/` | vendored linux-wallpaperengine |
| `patches/` | local patches for the engine |
| `install.sh` | installer |

## Development

Fast tests (no GTK, no display):

```bash
wpe-linux/scripts/test.sh
```

GTK 4 GUI tests under Xvfb:

```bash
wpe-linux/scripts/test.sh gui
```

CI is defined in `.github/workflows/ci.yml`. It runs the tests, checks shell syntax, and verifies that the engine patch applies cleanly to a clean `engine-src`.

## Known limitations

- Building the engine needs CEF (about 1 GB) and takes 10–30 minutes. Internet access is required.
- Some wallpapers use features the engine does not support yet. They are marked as unsupported in the library.
- KDE desktop icons over the wallpaper are experimental.

## License

GPL-3.0-or-later, see [LICENSE](wpe-linux/LICENSE). The engine, linux-wallpaperengine, is distributed under its own license, see `engine-src/LICENSE`.
