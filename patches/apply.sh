#!/usr/bin/env bash
#
# Applies all patches from this folder to the project sources.
#
# Each patch is looked up in engine-src and wallora: it is applied there.
# A patch that is already applied is skipped, so the script is safe to
# run any number of times. If a patch fits none of the folders
# (sources were edited by hand), the installation stops with an error.
#
# Called from install.sh; it can also be run on its own: ./patches/apply.sh
#
set -euo pipefail

PATCH_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$PATCH_DIR/.." && pwd)"
TARGETS=(engine-src wallora)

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

    # Already applied? Then the reverse check passes without errors.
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

    # Not applied: find the folder it fits and apply it.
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
    [[ -n "$state" ]] || die "патч $name не подходит ни к engine-src, ни к wallora: исходники, возможно, изменены вручную."
done

say "Все патчи проверены"
