# Engine source handling for build-engine.sh.
#
# Sourced by build-engine.sh and by tests.  The caller defines say, warn and
# need, and sets SOURCE, REF, DEFAULT_REF, UPSTREAM and CEF_TARBALL.
#
# Three cases for SOURCE:
#   * a vendored copy (src/ present, no .git): used as it is, nothing is fetched;
#   * a git checkout (.git present): checked out at REF, submodules updated;
#   * missing: cloned from UPSTREAM (needs the network, first time only).

prepare_source() {
    if [[ -d "$SOURCE/src" && ! -d "$SOURCE/.git" ]]; then
        say "Using vendored engine sources: $SOURCE"
        if [[ "$REF" != "$DEFAULT_REF" ]]; then
            warn "--ref is ignored for vendored sources; update ENGINE_PIN/DEFAULT_REF to change the engine version."
        fi
        return 0
    fi
    if [[ -d "$SOURCE/.git" ]]; then
        say "Using existing checkout: $SOURCE"
        if [[ "$REF" != "HEAD" ]]; then
            git -C "$SOURCE" fetch --tags --quiet origin || true
            git -C "$SOURCE" checkout --quiet "$REF" || {
                warn "Cannot check out $REF; staying on $(git -C "$SOURCE" rev-parse --short HEAD)"
            }
        fi
        if [[ -f "$SOURCE/.gitmodules" ]]; then
            git -C "$SOURCE" submodule update --init --recursive --quiet || warn "Submodule update failed"
        fi
        return 0
    fi
    if [[ -e "$SOURCE" ]] && [[ -n "$(ls -A "$SOURCE" 2>/dev/null)" ]]; then
        echo "$SOURCE exists but is neither a vendored engine copy (src/) nor a git checkout." >&2
        exit 1
    fi
    need git
    say "Cloning linux-wallpaperengine into $SOURCE"
    mkdir -p "$(dirname "$SOURCE")"
    git clone --quiet "$UPSTREAM" "$SOURCE"
    git -C "$SOURCE" checkout --quiet "$REF" 2>/dev/null || warn "Cannot check out $REF; using default branch"
    if [[ -f "$SOURCE/.gitmodules" ]]; then
        git -C "$SOURCE" submodule update --init --recursive --quiet || warn "Submodule update failed"
    fi
}

# CEF archive name suffix that CMake (DownloadCEF) expects on this machine.
cef_platform() {
    case "$(uname -m)" in
        x86_64|amd64) echo linux64 ;;
        aarch64|arm64) echo linuxarm64 ;;
        armv7l|armv7*) echo linuxarm ;;
        *) echo "" ;;
    esac
}

# Put a local CEF archive where CMake looks for it, so it does not download one.
# DownloadCEF checks an existing build/cef/<archive> against its SHA1 and
# downloads it again only when it does not match (or when there is no archive).
stage_cef() {
    [[ -n "${CEF_TARBALL:-}" ]] || return 0
    if [[ ! -f "$CEF_TARBALL" ]]; then
        echo "CEF archive not found: $CEF_TARBALL" >&2
        exit 1
    fi
    local version platform name
    version="$(tr -d '\r' < "$SOURCE/CMakeLists.txt" | sed -n 's/^set(CEF_VERSION "\(.*\)")$/\1/p' | head -n 1)"
    platform="$(cef_platform)"
    if [[ -z "$version" || -z "$platform" ]]; then
        echo "Cannot work out the CEF archive name for this machine (version='$version', platform='$platform')." >&2
        exit 1
    fi
    name="cef_binary_${version}_${platform}.tar.bz2"
    mkdir -p "$SOURCE/build/cef"
    cp -f "$CEF_TARBALL" "$SOURCE/build/cef/$name"
    say "CEF archive in place: build/cef/$name (no download)"
}
