# Where the engine comes from

The engine is not stored in this repository. The build (`wallora/scripts/build-engine.sh` and the root
`install.sh`) clones the fork <https://github.com/CyberF1nger67/linux-wallpaperengine> at a pinned commit
into `wallora/vendor/linux-wallpaperengine`. That folder is git-ignored.

- Upstream: <https://github.com/Almamu/linux-wallpaperengine> (GPL-3.0)
- Base commit: `a0ddce586e9ff12e9d31ca6b103f6036cc1b68fe`
- Branch with local changes: `wallora` in the fork
- Pinned commit: `183eea7d3d5e11800c235f34ee57941ceb872664`
- Local changes on top of the base commit:
  - CMake: the CEF archive is checked by SHA-1 and downloaded again when corrupt
    (`CMakeModules/DownloadCEF.cmake`); `CMakeModules/FindLZ4.cmake` is a project-owned module.
  - Engine: `--render-scale` / `WPE_RENDER_SCALE`, `--texture-quality`, `--texture-filter`, and colour
    adjustments (`--color-scheme`, `--color-temperature`, `--brightness`, `--contrast`, `--saturation`),
    in `src/WallpaperEngine/Render/` and `src/WallpaperEngine/Application/`.

## Updating the engine

1. In the fork, merge or rebase upstream `main` onto `wallora` and resolve conflicts. Push the branch.
2. Put the new commit hash in three places, so they stay the same:
   - `DEFAULT_REF` in `wallora/scripts/build-engine.sh`;
   - `ENGINE_PIN` in `install.sh`;
   - the `git checkout` line in `.github/workflows/ci.yml`.
3. Check: `wallora/scripts/test.sh fast`, then `wallora/scripts/build-engine.sh`.
