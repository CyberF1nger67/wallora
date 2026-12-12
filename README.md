# wallora

**Wallpaper Engine live wallpapers on Linux.** Use your Steam and Workshop library as your desktop
background, and control everything from the terminal or a graphical picker.

wallora is not affiliated with Valve, Steam, or Wallpaper Engine. You need a Wallpaper Engine
license on Steam to use the wallpapers.

Русская версия: [README.ru.md](README.ru.md).

## About

wallora lets you use your Steam Wallpaper Engine library on Linux. The project has three parts:

- **The `wallora` package** (Python 3.10+): a daemon, a command-line interface, and a picker. The
  daemon keeps one render process per monitor. The CLI and the windows control it over a local
  socket with a JSON protocol.
- **The `linux-wallpaperengine` engine**: a vendored copy of the upstream project with a local
  `--render-scale` change. It is the part that actually draws the wallpapers.
- **The GTK 4 picker**: a wallpaper grid, the Workshop store, per-wallpaper properties, and global
  settings.

The project is meant for personal use on a Linux desktop. It does not distribute wallpapers and
does not get around licensing: the library comes from your own Steam account, and Workshop
wallpapers require a Wallpaper Engine license.

**Requirements:** Linux with Wayland (layer-shell; GNOME through XWayland) or X11, Steam, a
Wallpaper Engine license, and Python 3.10+. The picker needs GTK 4 with PyGObject. Building the
engine takes 10–30 minutes and about 1 GB for CEF.

**Status:** under active development. The library, several monitors, presets, and render scale
work. KDE desktop icons over the wallpaper and some engine features are experimental or unsupported.

---

## Features

- **Steam and Workshop library.** Finds installed and subscribed wallpapers and shows previews,
  descriptions, and properties.
  The built-in wallpapers that ship with Wallpaper Engine are not listed or used. If a display still
  points at one of them, its status shows an error: choose another wallpaper.
- **Several monitors.** Each monitor gets its own render process and its own settings. Any setting
  can be overridden for a single display.
- **GTK 4 picker.** A wallpaper grid with search, a details card, per-wallpaper properties, and
  global settings.
- **Colour.** A colour-scheme button row (as in the wallpaper, greyscale, sepia, invert) and sliders
  for temperature, brightness, contrast, and saturation. Zero is neutral.
- **Filter and sort.** Filter the library by install date and size, and sort it by newest or oldest install, name, or size. The install date is when the wallpaper's folder was created on disk.
- **Stays on the desktop.** After unlock, resume from sleep, or the start of a desktop shell (DankMaterialShell, Plasma), the wallpaper surface is recreated so it is not stacked under the shell's own wallpaper.
- **Resource saving.** Pause on a fullscreen window, screen lock, idle time, battery power, or an
  open regular window. Frame rate, render scale, and texture quality can be adjusted.
- **Presets** `performance`, `balanced`, and `quality`, applied with one command.
- **Render scale** from 0.25 to 1.0: less video memory and GPU load, at the cost of sharpness.
- **Workshop shortcut.** `wallora get` opens a wallpaper in Steam so you can subscribe to it and
  download it.
- **Diagnostics.** `wallora doctor` checks the environment and reports what is wrong.

## Supported desktops

| Desktop | How it works |
|---|---|
| KDE Plasma (Wayland) | native Wayland layer surface (`layer-shell`); KDE desktop icons over the wallpaper are experimental |
| Niri and wlroots compositors | native Wayland layer surface (`layer-shell`) |
| GNOME (Wayland) | XWayland: the render window becomes a background window through `wallora-x11-helper`; desktop icons come from the Desktop Icons NG extension |
| X11 | the renderer draws directly onto the root window |

The main build platform is Fedora: the engine's build dependencies are mapped for dnf only. On
Debian and Ubuntu the installer sets up the other packages (GTK 4, Python), but the engine must be
built by hand; see [Installation](#installation).

## Quick start

The shortest path is one script, run from the project root:

```bash
./install.sh --render-scale 0.75 --start
```

The script asks which components to install, installs system packages (with `dnf` or `apt`),
builds the engine, installs the `wallora` wrapper, writes the settings, and with `--start` launches
the background daemon.

Without prompts:

```bash
./install.sh --yes                          # defaults
./install.sh --components gtk,engine        # choose components
./install.sh --components gtk --dry-run     # show what would be installed, install nothing
```

## Installation

### Choosing components

The `wallora` wrapper is always installed. The rest is optional:

| Component | What it installs |
|---|---|
| `engine` | builds the `linux-wallpaperengine` engine from the fork at a pinned commit (needed to show wallpapers; CEF ~1 GB, 10–30 minutes; build packages only for Fedora) |
| `gtk` | the GTK 4 picker (the main window, native on Wayland): `gtk4`, `python3-gobject` / `gir1.2-gtk-4.0`, `python3-gi` |

In the menu, a number toggles an item with the space bar, Enter continues, `a` selects all, and
`n` selects none.

Without prompts:

```bash
./install.sh --yes                          # defaults
./install.sh --components all               # everything
./install.sh --components gtk               # only the GTK 4 picker (an existing engine is left alone)
./install.sh --components gtk,engine        # several components
./install.sh --components none              # only the wrapper
```

To check the choice without installing anything: `./install.sh --components gtk --dry-run`.

If the packages are already installed: `./install.sh --no-deps --render-scale 0.75`.

The installer in the project root is the main entry point. It installs system packages, builds the
engine, chooses the windows, and then runs the wrapper stage itself. `wallora/scripts/install.sh`
is an internal stage for the wrapper and the systemd service. Run it directly only to reinstall the
service or the wrapper, for example `./wallora/scripts/install.sh --skip-engine`.

### Uninstalling

```bash
./wallora/scripts/install.sh --uninstall           # removes the wrapper, the user service and the GNOME extension
./wallora/scripts/install.sh --uninstall --purge   # also removes the configuration and state
```

The engine in `~/.local/opt/wallora/engine` is left in place by `--uninstall`.

### System packages (Fedora)

```bash
sudo dnf install -y cmake gcc gcc-c++ make pkgconf-pkg-config git which \
  alsa-lib-devel dbus-devel ffmpeg-free-devel fftw-devel freeglut-devel freetype-devel \
  glew-devel glfw-devel glm-devel gmp-devel gtk3 libX11-devel libXcursor-devel libXext-devel \
  libXi-devel libXinerama-devel libXrandr-devel libXScrnSaver-devel libXxf86vm-devel \
  libdrm-devel lz4-devel mesa-libEGL-devel mesa-libGL-devel mesa-libgbm-devel nspr nss \
  pulseaudio-libs-devel SDL2-devel wayland-devel wayland-protocols-devel zlib-ng-compat-devel
```

mpv and libavcodec with H.264/HEVC decoders need RPM Fusion:

```bash
sudo dnf install -y "https://mirrors.rpmfusion.org/free/fedora/rpmfusion-free-release-$(rpm -E %fedora).noarch.rpm"
sudo dnf install -y --allowerasing libavcodec-freeworld mpv mpv-devel
```

### Building the engine by hand

The engine sources are cloned from the fork at the pinned commit into `wallora/vendor/linux-wallpaperengine`,
with their submodules. The network is needed for that clone and for CEF (about 1 GB). To build without the network,
download the `cef_binary_<version>_<platform>.tar.bz2` archive beforehand and pass it with
`wallora/scripts/build-engine.sh --cef-tarball FILE` (or the `WPE_CEF_TARBALL` variable). Without an
archive, CMake downloads it itself, and a corrupt archive is detected by its SHA-1 and downloaded
again. The container build also pulls its image from the network; for a fully offline build use
`--native`.

```bash
git clone https://github.com/CyberF1nger67/linux-wallpaperengine.git wallora/vendor/linux-wallpaperengine
git -C wallora/vendor/linux-wallpaperengine checkout 183eea7d3d5e11800c235f34ee57941ceb872664
git -C wallora/vendor/linux-wallpaperengine submodule update --init --recursive
cd wallora/vendor/linux-wallpaperengine
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release -DBUILD_TESTING=OFF
cmake --build build -j$(nproc)
```

The binary is `build/output/linux-wallpaperengine`.

If the build fails in `src/WallpaperEngine/Render/RenderContext.cpp` or
`src/WallpaperEngine/Application/WallpaperApplication.cpp`, see [Known limitations](#known-limitations).

### Installing the engine by hand

This does what the project installer does:

```bash
PREFIX=~/.local/opt/wallora/engine
mkdir -p "$PREFIX"
cp -a wallora/vendor/linux-wallpaperengine/build/output/. "$PREFIX/"
cp -a wallora/vendor/linux-wallpaperengine/build/lib/libkissfft* "$PREFIX/" 2>/dev/null || true
chmod +x "$PREFIX/linux-wallpaperengine"
```

To keep the old version first: `cp -a ~/.local/opt/wallora/engine ~/wallora-engine-backup`.

### The wrapper

The `wallora` wrapper is part of the project (the `wallora/` folder); nothing else is needed.

### Enabling render_scale

In `~/.config/wallora/config.json`, in the `engine` block:

```json
"render_scale": 0.75
```

The range is 0.25–1.0; the default is 1.0. For one run only: `WPE_RENDER_SCALE=0.75`, or the flag
`--render-scale 0.75`.

Restart the wallpapers after changing it.

### Checking it

- The start-up log shows `render size 1440x810 (scale 0.75) for <monitor>` (on Full HD).
- VRAM: `nvidia-smi --query-gpu=memory.used --format=csv -l 2` (NVIDIA) or `radeontop` (AMD).
  Compare 1.0 and 0.75.
- Picture: small text gets softer, video changes little. The mouse and spanning work as before.

### Rolling back

Set `"render_scale": 1.0` in the configuration. The old engine can be restored from
`~/wallora-engine-backup`.

### Changing the engine

The local engine changes are commits on top of upstream in the engine fork (see `docs/ENGINE.md`).
Installing and building do not modify the sources.

### GTK 4 picker on Wayland

The GTK 4 picker runs natively on Wayland, without XWayland, and opens by default. The Workshop
store, wallpaper properties, settings, previews, and "download by link" are all in the GTK picker.

Dependencies: Fedora — `sudo dnf install gtk4 python3-gobject`; Debian/Ubuntu —
`sudo apt install gir1.2-gtk-4.0 python3-gi`.

The picker is GTK 4 only. If PyGObject or a display is unavailable, `wallora picker` prints the
reason and exits with an error. An old `ui.picker = "tk"` value in the configuration is ignored and
replaced with `auto`.

## Usage

Open the picker:

```bash
wallora picker
```

Common commands:

```bash
wallora list                    # wallpapers from Steam and the Workshop
wallora displays                # connected monitors
wallora apply <wallpaper> --display DP-1
wallora auto                    # random wallpapers, one per monitor
wallora preset balanced         # performance | balanced | quality
wallora fps 30
wallora set render_scale 0.75
wallora pause
wallora resume
wallora status
wallora doctor
```

For the full list: `wallora --help`.

## Settings

Most settings can be changed globally (`wallora set <name> <value>`) or for a single monitor. The
main ones:

| Setting | What it does |
|---|---|
| `fps` | frame-rate limit |
| `render_scale` | render scale, 0.25–1.0 |
| `texture_quality`, `texture_filter` | texture quality and filtering |
| `color_scheme`, `color_temperature`, `brightness`, `contrast`, `saturation` | wallpaper colour: scheme (as in the wallpaper, greyscale, sepia, invert), temperature (−100 cold … 100 warm), brightness, contrast, and saturation (−100…100, 0 = unchanged) |
| `transcode_video` | transcode video to the monitor's resolution |
| `pause_on_fullscreen`, `pause_on_lock`, `pause_on_idle` | when to pause |
| `pause_on_battery`, `battery_action`, `battery_fps` | behaviour on battery |
| `low_priority` | low process priority for the renderer |
| `volume`, `muted`, `audio_reactive` | wallpaper sound |
| `backend`, `layer` | display backend (chosen automatically) and layer |

The configuration is in `~/.config/wallora/config.json` (respecting `XDG_CONFIG_HOME`) and is
created on first start. State is kept in `~/.local/state/wallora`, the cache in `~/.cache/wallora`.

## How it works

```
 CLI (wallora) ──┐
 GTK picker ─────┼──► control socket (JSON) ──► daemon
 GNOME extension ┘                               │
                       ┌─────────────────────────┼───────────────┐
                       ▼                         ▼               ▼
              renderer for monitor 1    renderer for monitor 2   …
              (linux-wallpaperengine)   (linux-wallpaperengine)
                       │
                       ▼
              backend: layer-shell | x11-desktop | x11-root
```

- **The daemon** keeps one render process per monitor, restarts the ones that crash, and watches
  monitor hot-plug and fullscreen windows.
- **The engine** is [linux-wallpaperengine](https://github.com/Almamu/linux-wallpaperengine) at commit
  `a0ddce5` with local changes (render scale, colour, texture quality, CEF check). It is cloned from the fork
  at build time, pinned to `183eea7`; the changes are commits on top of upstream in the fork, see
  `docs/ENGINE.md`.
- **The protocol** between the CLI, the windows, and the daemon is one table in `protocol.py`.
  Settings are one registry in `options.py`, so a new setting is one line.

## Repository layout

| Path | Contents |
|---|---|
| `wallora/src/wallora/` | the Python package: daemon, CLI, GTK windows, engine, backends |
| `wallora/tests/` | tests (`unittest`) |
| `wallora/scripts/` | engine build, service installation, test runner |
| `wallora/native/` | `wallora-x11-helper` (C) |
| `wallora/gnome_extension/` | GNOME extension for desktop icons |
| `wallora/vendor/` | linux-wallpaperengine, cloned at build time (git-ignored) |
| `install.sh` | installer |
| `THIRD_PARTY_NOTICES.md` | licences of the bundled third-party code |

## Development

Fast tests (no GTK and no display):

```bash
wallora/scripts/test.sh
```

GTK 4 GUI tests under Xvfb:

```bash
wallora/scripts/test.sh gui
```

All tests: `wallora/scripts/test.sh all`.

`test.sh` runs every test module in its own process with a hard timeout (`timeout -s KILL`), so a
hung test cannot block the run. The GUI tests need `gir1.2-gtk-4.0`, `python3-gi`, and `xvfb`; without
`xvfb-run` they are skipped with a message.

Lint and CI: `.github/workflows/ci.yml`. CI runs pyflakes, syntax-checks the shell scripts, checks
that the `--render-scale` flag is in the pinned fork commit, runs the fast and GUI tests, and checks the
package selection of the Fedora `dnf` path with `--dry-run`.

### Manual check before a release (Fedora, dnf)

1. `./install.sh --yes --components all` completes without errors, and packages install through dnf.
2. `wallora status` shows the daemon and the engine.
3. `wallora picker` opens the GTK 4 window on Wayland.
4. Apply a wallpaper from the library and reboot: the wallpaper is restored through systemd.
5. `./install.sh --components none` leaves the engine and the windows untouched.

## Engine sources

The engine sources are not stored in this repository. `wallora/scripts/build-engine.sh` and `install.sh` clone
the fork `CyberF1nger67/linux-wallpaperengine` at commit `183eea7` into `wallora/vendor/` (git-ignored). The base
commit, the list of local changes and the update procedure are in [docs/ENGINE.md](docs/ENGINE.md).

## Known limitations

- Building the engine needs CEF (about 1 GB) and takes 10–30 minutes. Internet access is needed
  unless the CEF archive was downloaded beforehand (see above).
- Some wallpapers use features the engine does not support yet. Such wallpapers are marked as
  unsupported.
- KDE desktop icons over the wallpaper are experimental.
- Keeping the wallpaper above the desktop shell (see Features) is covered by unit tests only. It has not been checked in a live DankMaterialShell/Niri or Plasma session, so timing may need adjustment.
- `RenderContext.cpp` and `WallpaperApplication.cpp` were not compiled in the development
  environment (CEF was not available there). If the build fails in them, please send the error text:
  those are the first places where a fix may be needed.

## License

wallora is licensed under the GNU General Public License v3.0 or later. See [LICENSE](LICENSE).
The same license text is also kept in `wallora/LICENSE` for the Python package.

The linux-wallpaperengine engine, cloned from the fork at build time, is licensed under GPL-3.0, see
[LICENSE](https://github.com/CyberF1nger67/linux-wallpaperengine/blob/183eea7d3d5e11800c235f34ee57941ceb872664/LICENSE). Other third-party code is listed, with its licences, in
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
