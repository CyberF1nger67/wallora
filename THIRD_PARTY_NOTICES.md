# Third-party notices

This repository contains third-party code. Each component keeps its own license. The project itself
is GPL-3.0-or-later (see [LICENSE](LICENSE)). The table lists what is bundled here and where its
license text or notice is.

## Bundled in `engine-src/` (the linux-wallpaperengine engine)

The engine is an upstream project, <https://github.com/Almamu/linux-wallpaperengine>, under GPL-3.0
(see [engine-src/LICENSE](engine-src/LICENSE)). The local `--render-scale` change is GPL-3.0 as well.

| Component | Location | License | Notes |
|---|---|---|---|
| linux-wallpaperengine | `engine-src/src/` | GPL-3.0 | [engine-src/LICENSE](engine-src/LICENSE) |
| glslang | `engine-src/src/External/glslang-WallpaperEngine/` | BSD-3-Clause and other permissive terms per file | [LICENSE.txt](engine-src/src/External/glslang-WallpaperEngine/LICENSE.txt) |
| SPIRV-Cross | `engine-src/src/External/SPIRV-Cross-WallpaperEngine/` | Apache-2.0 | [LICENSE](engine-src/src/External/SPIRV-Cross-WallpaperEngine/LICENSE); further texts in `LICENSES/` (MIT, CC-BY-4.0, Khronos free use) |
| Khronos headers (`spirv.h`, `spirv.hpp`) | `engine-src/src/External/SPIRV-Cross-WallpaperEngine/` | Khronos free-use license (MIT-style) | [LicenseRef-KhronosFreeUse.txt](engine-src/src/External/SPIRV-Cross-WallpaperEngine/LICENSES/LicenseRef-KhronosFreeUse.txt) |
| kissfft | `engine-src/src/External/kissfft/` | BSD-3-Clause | [COPYING](engine-src/src/External/kissfft/COPYING) |
| stb (stb_image, stb_image_write) | `engine-src/src/External/stb/` | MIT (alternative A) or public domain (alternative B) | [LICENSE](engine-src/src/External/stb/LICENSE) |
| nlohmann/json | `engine-src/src/External/json/` | MIT | [LICENSE.MIT](engine-src/src/External/json/LICENSE.MIT) |
| argparse | `engine-src/src/External/argparse/` | MIT | [LICENSE](engine-src/src/External/argparse/LICENSE) |
| QuickJS | `engine-src/src/External/quickjs/` | MIT | [LICENSE](engine-src/src/External/quickjs/LICENSE) |
| MimeTypes | `engine-src/src/External/MimeTypes/` | MIT | [LICENSE](engine-src/src/External/MimeTypes/LICENSE) |
| CallStack for Windows and Linux (Jun Zhang) | `engine-src/src/WallpaperEngine/Debugging/CallStack.*` | BSD-3-Clause | notice in the file header |
| Wayland protocols `wlr-layer-shell` and `wlr-foreign-toplevel-management` (Drew DeVault and others) | `engine-src/protocols/` | permissive (X11/MIT-style) | copyright and permission notice in each XML file |
| CMake find-modules `FindDBus`, `FindPulseAudio`, `FindFFMPEG`, `FindMPV` | `engine-src/CMakeModules/` | BSD-style, per each file's header | notices are kept in the files; see the note below |
| CMake find-module `FindLZ4` | `engine-src/CMakeModules/` | GPL-3.0-or-later (written for this project) | replaces an unlicensed copy from `facebook/hhvm` |
| CMake find-module `FindXrandr` | `engine-src/CMakeModules/` | Boost Software License 1.0 | [header](engine-src/CMakeModules/FindXrandr.cmake) refers to `LICENSE_1_0.txt` |
| `DownloadCEF.cmake` (Chromium Embedded Framework authors) | `engine-src/CMakeModules/` | BSD-style (CEF) | notice in the file header |

Note on `FindMPV.cmake`: its header refers to a file `COPYING-CMAKE-SCRIPTS` for the full text. That
file is not present in upstream or in this repository. The copyright notice and the license reference
are kept in the file header.

## Used by the project, not bundled

- **Chromium Embedded Framework (CEF)** is downloaded at build time (`engine-src/CMakeModules/DownloadCEF.cmake`)
  and is licensed under BSD-style terms; its license file is included in the CEF archive.
- **GTK 4, PyGObject, mpv, FFmpeg, PulseAudio, and other system libraries** are installed from the
  distribution packages. Their licenses are those of the distribution packages (mostly LGPL or GPL).

## Project code

The following are part of this project and are GPL-3.0-or-later:

- `wallora/` (Python package, tests, scripts, GNOME extension, `wallora-x11-helper` in C).
- `install.sh`, `.github/`, and the documentation.
