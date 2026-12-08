# Вендорённые исходники движка

- Upstream: https://github.com/Almamu/linux-wallpaperengine
- Базовый коммит: `a0ddce586e9ff12e9d31ca6b103f6036cc1b68fe`
- Эта папка содержит чистый upstream без локальных правок. Локальные изменения лежат в `patches/linux-wallpaperengine-render-scale.patch` (флаг `--render-scale`) и накладываются `patches/apply.sh`; `install.sh` вызывает его автоматически. Ручная сборка без него соберёт движок без `--render-scale`.
- Submodules (glslang, SPIRV-Cross и др.) лежат здесь как файлы, чтобы сборка работала офлайн.

## Как обновить
1. Скачать нужный коммит upstream во временную папку.
2. Заменить содержимое `engine-src/` (кроме этого файла) и обновить базовый коммит выше.
3. Проверить, что патч ещё подходит к чистому upstream: `patch -p1 --dry-run -i ../patches/linux-wallpaperengine-render-scale.patch` из папки `engine-src`. Если нет, переписать патч на новую базу.
4. Пересобрать: `./install.sh --rebuild`.
