#!/usr/bin/env bash
#
# Shared packages and helpers for the installers (./install.sh and wallora/scripts/install.sh).
# Included via `source`; it does nothing by itself.
#
# This file owns the list of engine build packages. Functions that run
# privileged commands use the SUDO variable and, if present, the run function from
# the calling script, so that --dry-run works.

# Packages for building linux-wallpaperengine (Fedora).
ENGINE_BUILD_PACKAGES=(
    alsa-lib-devel cmake dbus-devel ffmpeg-free-devel fftw-devel freeglut-devel
    freetype-devel gcc gcc-c++ git glew-devel glfw-devel glm-devel gmp-devel gtk3
    libX11-devel libXcursor-devel libXext-devel libXi-devel libXinerama-devel
    libXrandr-devel libXScrnSaver-devel libXxf86vm-devel libdrm-devel lz4-devel make
    mesa-libEGL-devel mesa-libGL-devel mesa-libgbm-devel nspr nss pkgconf-pkg-config
    pulseaudio-libs-devel SDL2-devel wayland-devel wayland-protocols-devel which
    zlib-ng-compat-devel
)

# Package manager family: dnf, apt or none. WPE_PKG_FAMILY overrides it (for tests).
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

# Runs a command through the caller's run() (if it exists), otherwise directly.
pkg_run() {
    if declare -F run >/dev/null 2>&1; then run "$@"; else "$@"; fi
}

# RPM Fusion (Fedora): the repository, plus full codecs for video wallpapers and the mpv
# headers that the engine build needs. Used on dnf only.
RPMFUSION_URL="https://mirrors.rpmfusion.org/free/fedora/rpmfusion-free-release-$(rpm -E %fedora 2>/dev/null || echo 40).noarch.rpm"

dnf_install_rpmfusion_codecs() {
    if ! pkg_run ${SUDO:-} dnf -y install "$RPMFUSION_URL"; then
        echo "  ! RPM Fusion could not be enabled; H.264/HEVC video wallpapers may not play." >&2
    fi
    pkg_run ${SUDO:-} dnf -y install --allowerasing --setopt=install_weak_deps=False libavcodec-freeworld mpv mpv-devel
}
