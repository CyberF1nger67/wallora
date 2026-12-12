#!/usr/bin/env bash
#
# Runs tests module by module, each in its own process with a hard timeout.
#
#   scripts/test.sh          fast tests (no GTK or display)
#   scripts/test.sh gui      GTK 4 GUI tests under xvfb-run (need gir1.2-gtk-4.0, python3-gi, xvfb)
#   scripts/test.sh all      everything together
#
# Some tests start child processes that keep stdout open, so
# a plain timeout does not kill them: we use -s KILL.
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
export PYTHONPATH="$ROOT/src${PYTHONPATH:+:$PYTHONPATH}"
TIMEOUT="${WPE_TEST_TIMEOUT:-120}"
MODE="${1:-fast}"

run_one() {
    local mod="$1" log
    log="$(mktemp)"
    if timeout -s KILL "$TIMEOUT" python3 -m unittest "tests.$mod" >"$log" 2>&1; then
        printf '  ok    %s\n' "$mod"; rm -f "$log"; return 0
    fi
    printf '  FAIL  %s\n' "$mod"; tail -n 20 "$log" | sed 's/^/        /'; rm -f "$log"; return 1
}

mods_fast=(); mods_gui=()
for f in tests/test_*.py; do
    m="$(basename "$f" .py)"
    case "$m" in test_gtk_*|test_gui_*) mods_gui+=("$m") ;; *) mods_fast+=("$m") ;; esac
done

failed=0
if [[ "$MODE" == "fast" || "$MODE" == "all" ]]; then
    echo "== быстрые тесты (${#mods_fast[@]})"
    for m in "${mods_fast[@]}"; do run_one "$m" || failed=$((failed + 1)); done
fi
if [[ "$MODE" == "gui" || "$MODE" == "all" ]]; then
    if command -v xvfb-run >/dev/null 2>&1; then
        echo "== GUI-тесты GTK 4 под xvfb (${#mods_gui[@]})"
        for m in "${mods_gui[@]}"; do
            log="$(mktemp)"
            if timeout -s KILL "$TIMEOUT" xvfb-run -a python3 -m unittest "tests.$m" >"$log" 2>&1; then
                printf '  ok    %s\n' "$m"
            else
                printf '  FAIL  %s\n' "$m"; tail -n 20 "$log" | sed 's/^/        /'; failed=$((failed + 1))
            fi
            rm -f "$log"
        done
    else
        echo "== GUI-тесты пропущены: нет xvfb-run (установите xvfb)"
    fi
fi

if [[ $failed -eq 0 ]]; then echo "Все выбранные тесты прошли."; else echo "Провалов: $failed"; fi
exit $(( failed > 0 ))
