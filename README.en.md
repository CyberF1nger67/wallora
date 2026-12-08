# wallora

**Wallpaper Engine live wallpapers on Linux.** Take your library from Steam and the Workshop, show it on your desktop, and control everything from the terminal or a graphical picker.

This project is not affiliated with Valve, Steam, or Wallpaper Engine. You need a Wallpaper Engine license on Steam to use the wallpapers.

Русская версия: [README.md](README.md).

## About the project

`wallora` is a set of tools that lets you use your Steam Wallpaper Engine library on Linux. The project has three parts:

- **The `wallora` package** (Python 3.10+): the daemon, the CLI, and the picker. The daemon keeps one render process per monitor; the CLI and the windows control it over a local socket with a JSON protocol.
- **The `linux-wallpaperengine` engine**: a vendored copy of the upstream project with a local `--render-scale` patch. It is the part that actually draws the wallpapers.
- **The GTK 4 picker**: a wallpaper grid, the Workshop store, wallpaper properties, and global settings.

The project is meant for personal use on a Linux desktop. It does not distribute wallpapers and does not bypass licensing: the library comes from your own Steam account, and Workshop wallpapers require a Wallpaper Engine license.

**Requirements:** Linux with Wayland (layer-shell; GNOME via XWayland) or X11, Steam, a Wallpaper Engine license, and Python 3.10+. The picker needs GTK 4 with PyGObject. Building the engine takes 10–30 minutes and about 1 GB for CEF.

**Status:** the project is under active development. The library, multiple monitors, presets, and render scale work. KDE desktop icons over the wallpaper and some engine features remain experimental or unsupported.

---

## Features

- **Steam and Workshop library.** Finds installed and subscribed wallpapers, shows previews, descriptions, and properties.
- **Multiple monitors.** Each monitor gets its own render process and its own settings. Any setting can be overridden for a single display.
- **GTK 4 picker.** A wallpaper grid with search, a details card, per-wallpaper properties, and global settings.
- **Resource saving.** Pause on fullscreen windows, screen lock, idle time, battery power, or an open regular window. Frame rate, render scale, and texture quality are adjustable.
- **Presets.** `performance`, `balanced`, and `quality`, applied with one command.
- **Render scale** from 0.25 to 1.0: less VRAM and GPU load at the cost of sharpness.
- **Workshop shortcut.** `wallora get` opens a wallpaper in Steam so you can subscribe and download it.
- **Diagnostics.** `wallora doctor` checks the environment and points out what is wrong.

## Supported desktops

| Desktop | How it works |
|---|---|
| KDE Plasma (Wayland) | native Wayland layer surfaces (`layer-shell`); KDE desktop icons over the wallpaper are experimental |
| Niri and wlroots compositors | native Wayland layer surfaces (`layer-shell`) |
| GNOME (Wayland) | XWayland: the render window is turned into a background window by `wallora-x11-helper`; desktop icons come from the Desktop Icons NG extension |
| X11 | the renderer paints directly onto the root window |

The main build target is Fedora: engine build dependencies are only mapped for dnf. The installer sets up the other packages on Debian and Ubuntu (GTK 4, Python), but the engine build there has to be prepared by hand, see [Installation](#installation).

## Quick start

The shortest path is a single script, run from the project root:

```bash
./install.sh --render-scale 0.75 --start
```

The script asks which components to install, installs system packages (`dnf` or `apt`), builds the engine, installs the `wallora` wrapper, writes the settings, and with `--start` launches the background daemon.

Without prompts:

```bash
./install.sh --yes                        # defaults
./install.sh --components gtk,engine      # pick components
./install.sh --components gtk --dry-run   # preview without installing
```

## Installation

### Choosing components

The `wallora` wrapper is always installed. Everything else is optional:

| Component | What it installs |
|---|---|
| `engine` | builds the `linux-wallpaperengine` engine from `engine-src` (required to show wallpapers; CEF ~1 GB, 10–30 minutes; build packages are only mapped for Fedora) |
| `gtk` | the GTK 4 picker (the main UI, native on Wayland): `gtk4`, `python3-gobject` / `gir1.2-gtk-4.0`, `python3-gi` |

In the menu, use the number keys and space to toggle an item, Enter to continue, `a` for all, `n` for none.

Without prompts:

```bash
./install.sh --yes                       # defaults
./install.sh --components all            # everything
./install.sh --components gtk            # only the GTK 4 picker (an existing engine is left alone)
./install.sh --components gtk,engine     # several components
./install.sh --components none           # wrapper only
```

To check your selection without installing anything: `./install.sh --components gtk --dry-run`.

If the packages are already installed: `./install.sh --no-deps --render-scale 0.75`.

The installer in the project root is the main one. It installs system packages, builds the engine, lets you choose the windows, and then runs the wrapper stage itself. `wallora/scripts/install.sh` is the internal wrapper and systemd service stage. Run it directly only to reinstall the service or the wrapper, for example `./wallora/scripts/install.sh --skip-engine`.

### System packages (Fedora)

```bash
sudo dnf install -y cmake gcc gcc-c++ make pkgconf-pkg-config git which \
  alsa-lib-devel dbus-devel ffmpeg-free-devel fftw-devel freeglut-devel freetype-devel \
  glew-devel glfw-devel glm-devel gmp-devel gtk3 libX11-devel libXcursor-devel libXext-devel \
  libXi-devel libXinerama-devel libXrandr-devel libXScrnSaver-devel libXxf86vm-devel \
  libdrm-devel lz4-devel mesa-libEGL-devel mesa-libGL-devel mesa-libgbm-devel nspr nss \
  pulseaudio-libs-devel SDL2-devel wayland-devel wayland-protocols-devel zlib-ng-compat-devel
```

mpv and libavcodec with H.264/HEVC decoders require RPM Fusion:

```bash
sudo dnf install -y "https://mirrors.rpmfusion.org/free/fedora/rpmfusion-free-release-$(rpm -E %fedora).noarch.rpm"
sudo dnf install -y --allowerasing libavcodec-freeworld mpv mpv-devel
```

### Building the engine manually

The engine sources are already in `engine-src` with their submodules, so no network is needed for them. Only CEF (about 1 GB) is downloaded. To build without network, download the `cef_binary_<version>_<platform>.tar.bz2` archive beforehand and pass it with `wallora/scripts/build-engine.sh --cef-tarball FILE` (or the `WPE_CEF_TARBALL` variable). Without an archive, CMake downloads it itself. The container build also pulls its image from the network; for a fully offline build use `--native`.

```bash
cd engine-src
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release -DBUILD_TESTING=OFF
cmake --build build -j$(nproc)
```

The built binary is `build/output/linux-wallpaperengine`.

If the build fails in `src/WallpaperEngine/Render/RenderContext.cpp` or `src/WallpaperEngine/Application/WallpaperApplication.cpp`, see [Known limitations](#known-limitations).

### Installing the engine manually

This does exactly what the project installer does:

```bash
PREFIX=~/.local/opt/wallora/engine
mkdir -p "$PREFIX"
cp -a engine-src/build/output/. "$PREFIX/"
cp -a engine-src/build/lib/libkissfft* "$PREFIX/" 2>/dev/null || true
chmod +x "$PREFIX/linux-wallpaperengine"
```

To keep the previous version first: `cp -a ~/.local/opt/wallora/engine ~/wallora-engine-backup`.

### Wrapper

The `wallora` wrapper is already part of the project (the `wallora/` folder), so no separate step is needed.

### Enabling render_scale

In `~/.config/wallora/config.json`, in the `engine` block:

```json
"render_scale": 0.75
```

Range 0.25–1.0. Default is 1.0. For a one-off run: `WPE_RENDER_SCALE=0.75` or the `--render-scale 0.75` flag.

Restart the wallpapers after changing it.

### Verifying

- At startup the log shows: `render size 1440x810 (scale 0.75) for <monitor>` (on Full HD).
- VRAM: `nvidia-smi --query-gpu=memory.used --format=csv -l 2` (NVIDIA) or `radeontop` (AMD). Compare 1.0 and 0.75.
- Picture: small text gets softer, video changes little. Mouse and span work as before.

### Rollback

Set `"render_scale": 1.0` in the config. To restore the old engine, copy it back from `~/wallora-engine-backup`.

### Engine patch

The `--render-scale` flag is a commit in the `engine-src` history on top of upstream. Installing and building do not apply anything to the sources.

### GTK 4 picker on Wayland

The GTK 4 picker runs natively on Wayland, without XWayland, and opens by default. The Workshop store, wallpaper properties, settings, preview, and "Download from link" are all in the GTK version.

Dependencies: Fedora — `sudo dnf install gtk4 python3-gobject`; Debian/Ubuntu — `sudo apt install gir1.2-gtk-4.0 python3-gi`.

The picker is GTK 4 only. If PyGObject or a display is unavailable, `wallora picker` prints the reason and exits with an error. The old value `ui.picker = "tk"` in the config is ignored and replaced with `auto`.

## Usage

Open the wallpaper picker:

```bash
wallora picker
```

Common commands:

```bash
wallora list                  # wallpapers from Steam and the Workshop
wallora displays              # connected monitors
wallora apply <wallpaper> --display DP-1
wallora auto                  # random supported wallpaper on each monitor
wallora preset balanced       # performance | balanced | quality
wallora fps 30
wallora set render_scale 0.75
wallora pause / resume
wallora status
wallora doctor
```

Full list: `wallora --help`.

## Settings

Most settings can be changed globally (`wallora set <name> <value>`) or for a single monitor. The main ones:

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

The config file is `~/.config/wallora/config.json` (respecting `XDG_CONFIG_HOME`) and is created on first run. Set `WPE_CONFIG` to use another file. State lives in `~/.local/state/wallora`, cache in `~/.cache/wallora`.

## How it works

```
 CLI (wallora) ──┐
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
- **The engine** is [linux-wallpaperengine](https://github.com/Almamu/linux-wallpaperengine), vendored in `engine-src/` at commit `a0ddce5`. The local change (the `--render-scale` flag) is already in `engine-src/` as a separate commit on top of upstream.
- **The protocol** between the CLI, the windows, and the daemon is defined by one table in `protocol.py`. Settings are defined by one registry in `options.py`, so adding a setting is one line.

## Repository layout

| Path | Contents |
|---|---|
| `wallora/src/wallora/` | Python package: daemon, CLI, GTK windows, engine, backends |
| `wallora/tests/` | tests (`unittest`) |
| `wallora/scripts/` | engine build, service install, test runner |
| `wallora/native/` | `wallora-x11-helper` (C) |
| `wallora/gnome_extension/` | GNOME extension for desktop icons |
| `engine-src/` | vendored linux-wallpaperengine |
| `install.sh` | installer |

## Development

Fast tests (no GTK, no display):

```bash
wallora/scripts/test.sh
```

GTK 4 GUI tests under Xvfb:

```bash
wallora/scripts/test.sh gui
```

All tests together: `wallora/scripts/test.sh all`.

`test.sh` runs each test module in a separate process with a hard timeout (`timeout -s KILL`), so a hung test cannot block the whole run. GUI tests need `gir1.2-gtk-4.0`, `python3-gi`, and `xvfb`; without `xvfb-run` they are skipped with a message.

CI is defined in `.github/workflows/ci.yml`. It runs the tests, checks shell syntax, and verifies that the engine patch applies cleanly to a clean `engine-src`. Only the package selection in `--dry-run` is checked automatically.

### Manual checks before a release (Fedora, dnf)

1. `./install.sh --yes --components all` completes without errors, and packages are installed via dnf.
2. `wallora status` shows the daemon and the engine.
3. `wallora picker` opens the GTK 4 window on Wayland.
4. Apply a wallpaper from the library and reboot: wallpapers are restored through systemd.
5. `./install.sh --components none` does not touch the engine or the windows.

## Engine sources

`engine-src/` is vendored, so the build works offline. The upstream base commit and the update procedure are recorded in `engine-src/VENDORED.md`. The folder takes up several dozen megabytes in git; `git gc` shrinks `.git`, but the sources themselves remain.

## Known limitations

- Building the engine needs CEF (about 1 GB) and takes 10–30 minutes. Internet access is needed unless the CEF archive was downloaded beforehand (see above).
- Some wallpapers use features the engine does not support yet. They are marked as unsupported in the library.
- KDE desktop icons over the wallpaper are experimental.
- `RenderContext.cpp` and `WallpaperApplication.cpp` were never compiled in the development environment (no CEF available). If the build fails in them, please send the error text: these are the first places where a fix may be needed.

## License

GPL-3.0-or-later, see [LICENSE](wallora/LICENSE). The engine, linux-wallpaperengine, is distributed under its own license, see `engine-src/LICENSE`.
