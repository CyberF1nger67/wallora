# Third-party notices

This repository contains third-party code. Each component keeps its own license. The project itself
is GPL-3.0-or-later (see [LICENSE](LICENSE)). The table lists what is bundled here and where its
license text or notice is.

## Engine (linux-wallpaperengine, cloned from the fork at build time)

Paths in the table below are relative to the root of the fork at commit `183eea7`.

The engine is an upstream project, <https://github.com/Almamu/linux-wallpaperengine>, under GPL-3.0
(see [LICENSE](https://github.com/CyberF1nger67/linux-wallpaperengine/blob/183eea7d3d5e11800c235f34ee57941ceb872664/LICENSE)). The local `--render-scale` change is GPL-3.0 as well.

| Component | Location | License | Notes |
|---|---|---|---|
| linux-wallpaperengine | `src/` | GPL-3.0 | [LICENSE](https://github.com/CyberF1nger67/linux-wallpaperengine/blob/183eea7d3d5e11800c235f34ee57941ceb872664/LICENSE) |
| glslang | `src/External/glslang-WallpaperEngine/` | BSD-3-Clause and other permissive terms per file | [LICENSE.txt](https://github.com/CyberF1nger67/linux-wallpaperengine/blob/183eea7d3d5e11800c235f34ee57941ceb872664/src/External/glslang-WallpaperEngine/LICENSE.txt) |
| SPIRV-Cross | `src/External/SPIRV-Cross-WallpaperEngine/` | Apache-2.0 | [LICENSE](https://github.com/CyberF1nger67/linux-wallpaperengine/blob/183eea7d3d5e11800c235f34ee57941ceb872664/src/External/SPIRV-Cross-WallpaperEngine/LICENSE); further texts in `LICENSES/` (MIT, CC-BY-4.0, Khronos free use) |
| Khronos headers (`spirv.h`, `spirv.hpp`) | `src/External/SPIRV-Cross-WallpaperEngine/` | Khronos free-use license (MIT-style) | [LicenseRef-KhronosFreeUse.txt](https://github.com/CyberF1nger67/linux-wallpaperengine/blob/183eea7d3d5e11800c235f34ee57941ceb872664/src/External/SPIRV-Cross-WallpaperEngine/LICENSES/LicenseRef-KhronosFreeUse.txt) |
| kissfft | `src/External/kissfft/` | BSD-3-Clause | [COPYING](https://github.com/CyberF1nger67/linux-wallpaperengine/blob/183eea7d3d5e11800c235f34ee57941ceb872664/src/External/kissfft/COPYING) |
| stb (stb_image, stb_image_write) | `src/External/stb/` | MIT (alternative A) or public domain (alternative B) | [LICENSE](https://github.com/CyberF1nger67/linux-wallpaperengine/blob/183eea7d3d5e11800c235f34ee57941ceb872664/src/External/stb/LICENSE) |
| nlohmann/json | `src/External/json/` | MIT | [LICENSE.MIT](https://github.com/CyberF1nger67/linux-wallpaperengine/blob/183eea7d3d5e11800c235f34ee57941ceb872664/src/External/json/LICENSE.MIT) |
| argparse | `src/External/argparse/` | MIT | [LICENSE](https://github.com/CyberF1nger67/linux-wallpaperengine/blob/183eea7d3d5e11800c235f34ee57941ceb872664/src/External/argparse/LICENSE) |
| QuickJS | `src/External/quickjs/` | MIT | [LICENSE](https://github.com/CyberF1nger67/linux-wallpaperengine/blob/183eea7d3d5e11800c235f34ee57941ceb872664/src/External/quickjs/LICENSE) |
| MimeTypes | `src/External/MimeTypes/` | MIT | [LICENSE](https://github.com/CyberF1nger67/linux-wallpaperengine/blob/183eea7d3d5e11800c235f34ee57941ceb872664/src/External/MimeTypes/LICENSE) |
| CallStack for Windows and Linux (Jun Zhang) | `src/WallpaperEngine/Debugging/CallStack.*` | BSD-3-Clause | notice in the file header |
| Wayland protocols `wlr-layer-shell` and `wlr-foreign-toplevel-management` (Drew DeVault and others) | `protocols/` | permissive (X11/MIT-style) | copyright and permission notice in each XML file |
| CMake find-modules `FindDBus`, `FindPulseAudio`, `FindFFMPEG`, `FindMPV` | `CMakeModules/` | BSD-style, per each file's header | notices are kept in the files; see the note below |
| CMake find-module `FindLZ4` | `CMakeModules/` | GPL-3.0-or-later (written for this project) | replaces an unlicensed copy from `facebook/hhvm` |
| CMake find-module `FindXrandr` | `CMakeModules/` | Boost Software License 1.0 | [header](https://github.com/CyberF1nger67/linux-wallpaperengine/blob/183eea7d3d5e11800c235f34ee57941ceb872664/CMakeModules/FindXrandr.cmake) refers to `LICENSE_1_0.txt` |
| `DownloadCEF.cmake` (Chromium Embedded Framework authors) | `CMakeModules/` | BSD-style (CEF) | notice in the file header |

Note on `FindMPV.cmake`: its header refers to a file `COPYING-CMAKE-SCRIPTS` for the full text. That
file is not present in upstream or in this repository. The copyright notice and the license reference
are kept in the file header.

## Used by the project, not bundled

- **Chromium Embedded Framework (CEF)** is downloaded at build time (`CMakeModules/DownloadCEF.cmake`)
  and is licensed under BSD-style terms; its license file is included in the CEF archive.
- **GTK 4, PyGObject, mpv, FFmpeg, PulseAudio, and other system libraries** are installed from the
  distribution packages. Their licenses are those of the distribution packages (mostly LGPL or GPL).

## Project code

The following are part of this project and are GPL-3.0-or-later:

- `wallora/` (Python package, tests, scripts, GNOME extension, `wallora-x11-helper` in C).
- `install.sh`, `.github/`, and the documentation.
