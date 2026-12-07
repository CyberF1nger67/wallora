#!/usr/bin/env bash
#
# Применяет все патчи из этой папки к исходникам проекта.
#
# Каждый патч ищется в папках engine-src и wpe-linux: туда он и ляжет.
# Патч, который уже применён, пропускается, поэтому скрипт безопасно
# запускать сколько угодно раз. Если патч не подходит ни к одной папке
# (исходники изменены вручную), установка останавливается с ошибкой.
#
# Вызывается из install.sh; можно запустить и отдельно: ./patches/apply.sh
#
set -euo pipefail

PATCH_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$PATCH_DIR/.." && pwd)"
TARGETS=(engine-src wpe-linux)

say() { printf '\033[1;34m==>\033[0m %s\n' "$*"; }
die() { printf '\033[1;31m error:\033[0m %s\n' "$*" >&2; exit 1; }

command -v patch >/dev/null 2>&1 || die "Нужна программа patch (dnf install patch)."

shopt -s nullglob
patches=("$PATCH_DIR"/*.patch)
if [[ ${#patches[@]} -eq 0 ]]; then
    say "Патчей нет"
    exit 0
fi

for patch_file in "${patches[@]}"; do
    name="$(basename "$patch_file")"
    state=""

    # Уже применён? Тогда обратный прогон пройдёт без ошибок.
    for target in "${TARGETS[@]}"; do
        dir="$ROOT/$target"
        [[ -d "$dir" ]] || continue
        if (cd "$dir" && patch -p1 -R -s -f --dry-run -i "$patch_file") >/dev/null 2>&1; then
            say "уже применён: $name ($target)"
            state="done"
            break
        fi
    done
    [[ -n "$state" ]] && continue

    # Не применён: ищем папку, к которой он подходит, и применяем.
    for target in "${TARGETS[@]}"; do
        dir="$ROOT/$target"
        [[ -d "$dir" ]] || continue
        if (cd "$dir" && patch -p1 -s -f --dry-run -i "$patch_file") >/dev/null 2>&1; then
            (cd "$dir" && patch -p1 -s -f --no-backup-if-mismatch -i "$patch_file")
            say "применён: $name → $target"
            state="done"
            break
        fi
    done
    [[ -n "$state" ]] || die "патч $name не подходит ни к engine-src, ни к wpe-linux: исходники, возможно, изменены вручную."
done

say "Все патчи проверены"
