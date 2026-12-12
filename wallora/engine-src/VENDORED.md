# Engine sources (engine-src)

`engine-src/` is the linux-wallpaperengine engine (GPL-3.0), copied here together with its
dependencies so that the build does not need the network (except for CEF, see the README).

- Upstream: https://github.com/Almamu/linux-wallpaperengine
- Base commit: `a0ddce586e9ff12e9d31ca6b103f6036cc1b68fe`
- Local changes on top of the base commit:
  - CMake: the CEF archive is checked by SHA-1 and downloaded again when corrupt
    (`CMakeModules/DownloadCEF.cmake`); `CMakeModules/FindLZ4.cmake` is a project-owned module.
  - Engine: `--render-scale` / `WPE_RENDER_SCALE`, `--texture-quality`, `--texture-filter`, and
    colour adjustments (`--color-scheme`, `--color-temperature`, `--brightness`, `--contrast`,
    `--saturation`), in `src/WallpaperEngine/Render/` and `src/WallpaperEngine/Application/`.

The same changes are kept as commits on top of the base commit in the engine fork (branch `wallora`).
The fork is the place where the engine is developed; this folder is a copy of it.

## Updating the engine

1. In the fork, merge or rebase upstream `main` onto the `wallora` branch and resolve conflicts.
2. Copy the new tree of the fork into `engine-src/`, keeping the dependencies in `src/External/`
   (they come from the submodules pinned by upstream).
3. Update the base commit above.
4. Check: `wallora/scripts/test.sh fast`, then rebuild the engine with `wallora/scripts/build-engine.sh`.

## Not stored in this repository

Folders that the build does not use were removed from the copy: the reference outputs of
SPIRV-Cross (`src/External/SPIRV-Cross-WallpaperEngine/reference/`, used only by `test_shaders.py`)
and the quickjs tests (`src/External/quickjs/tests/`). They exist in upstream and in the fork.
