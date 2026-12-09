# Исходники движка (engine-src)

- Upstream: https://github.com/Almamu/linux-wallpaperengine
- Базовый коммит: `a0ddce586e9ff12e9d31ca6b103f6036cc1b68fe`
- Папка — вендорная копия upstream вместе с его сабмодулями (glslang, SPIRV-Cross, stb, json и др.), которые лежат здесь обычными файлами. Для сборки исходников сеть не нужна. Сеть нужна только для CEF (см. README, раздел «Сборка движка вручную»).
- Локальная правка `--render-scale` — отдельный коммит в истории репозитория проекта, а не патч-файл. Найти его: `git log --format='%h %s' --grep=render-scale -- engine-src`. Показать только движок: `git show <коммит> -- engine-src`.

## Обновление upstream

Нужна сеть, выполняется вручную, сборка при этом сеть не использует.

1. Найти коммит правки: `R=$(git log -1 --format=%H --grep=render-scale -- engine-src)`.
2. Сохранить её: `git show $R -- engine-src > /tmp/render-scale.patch`.
3. Заменить содержимое `engine-src` новым upstream (сабмодули — обычными файлами, без `.git`), обновить базовый коммит выше, закоммитить «engine: upstream <новый коммит>».
4. Наложить правку: `git apply -3 /tmp/render-scale.patch`, разрешить конфликты, закоммитить «engine: --render-scale поверх <новый коммит>».
5. Проверить: `wallora/scripts/test.sh fast`, затем пересобрать движок (`wallora/scripts/build-engine.sh`).

## Что не хранится в репозитории

Из вендорной копии удалены папки, которые сборка не использует: эталонные выходы SPIRV-Cross (`src/External/SPIRV-Cross-WallpaperEngine/reference/`, используются только скриптом `test_shaders.py`) и тесты quickjs (`src/External/quickjs/tests/`, используются только для test262). Они есть в upstream и вернутся при обновлении по процедуре ниже; удалять их заново не нужно.
