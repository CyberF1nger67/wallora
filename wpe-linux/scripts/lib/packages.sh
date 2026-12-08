#!/usr/bin/env bash
#
# Общие пакеты и помощники для установщиков (./install.sh и wpe-linux/scripts/install.sh).
# Подключается через `source`; сам ничего не делает.
#
# Владелец списка пакетов сборки движка — этот файл. Функции, которые вызывают
# команды с правами, используют переменные SUDO и (если есть) функцию run из
# вызывающего скрипта, чтобы работал --dry-run.

# Пакеты для сборки linux-wallpaperengine (Fedora).
ENGINE_BUILD_PACKAGES=(
    alsa-lib-devel cmake dbus-devel ffmpeg-free-devel fftw-devel freeglut-devel
    freetype-devel gcc gcc-c++ git glew-devel glfw-devel glm-devel gmp-devel gtk3
    libX11-devel libXcursor-devel libXext-devel libXi-devel libXinerama-devel
    libXrandr-devel libXScrnSaver-devel libXxf86vm-devel libdrm-devel lz4-devel make
    mesa-libEGL-devel mesa-libGL-devel mesa-libgbm-devel nspr nss pkgconf-pkg-config
    pulseaudio-libs-devel SDL2-devel wayland-devel wayland-protocols-devel which
    zlib-ng-compat-devel
)

# Семейство пакетного менеджера: dnf, apt или none. WPE_PKG_FAMILY переопределяет (для проверок).
pkg_family() {
    if [[ -n "${WPE_PKG_FAMILY:-}" ]]; then
        echo "$WPE_PKG_FAMILY"
    elif [[ -f /etc/fedora-release ]]; then
        echo dnf
    elif command -v apt-get >/dev/null 2>&1; then
        echo apt
    else
        echo none
    fi
}

# Запуск команды через run() вызывающего скрипта (если она есть), иначе напрямую.
pkg_run() {
    if declare -F run >/dev/null 2>&1; then run "$@"; else "$@"; fi
}

# RPM Fusion (Fedora): подключает репозиторий и ставит полные кодеки для видеообоев
# и заголовки mpv, которые нужны сборке движка. Вызывается только на dnf.
dnf_install_rpmfusion_codecs() {
    local url="https://mirrors.rpmfusion.org/free/fedora/rpmfusion-free-release-$(rpm -E %fedora 2>/dev/null || echo 40).noarch.rpm"
    pkg_run ${SUDO:-} dnf -y install "$url" || true
    pkg_run ${SUDO:-} dnf -y install --allowerasing --setopt=install_weak_deps=False libavcodec-freeworld mpv mpv-devel
}
