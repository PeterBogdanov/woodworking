#!/bin/sh
# Installs or updates boardcam @VERSION@ for the current user, without root:
#   curl -fsSL https://github.com/@REPOSITORY@/releases/latest/download/install.sh | sh
#
#   install.sh --archive FILE   install a package that is already downloaded
#   install.sh --uninstall      remove boardcam, keep ~/boardcam-data
set -eu

url='https://github.com/@REPOSITORY@/releases/download/@TAG@/@ARCHIVE@'
sha256='@SHA256@'

fail() {
    echo "install.sh: $*" >&2
    exit 1
}

download() {
    if command -v curl >/dev/null; then
        curl -fL --progress-bar -o "$2" "$1"
    elif command -v wget >/dev/null; then
        wget -O "$2" "$1"
    else
        fail "curl or wget is needed"
    fi
}

desktop_entry() {
    cat <<ENTRY
[Desktop Entry]
Type=Application
Name=boardcam
Comment=CAM for a wood CNC router
Comment[ru]=CAM для фрезерного станка по дереву
Exec="$dir/boardcam"
Terminal=true
Categories=Graphics;Engineering;
ENTRY
}

main() {
    share="${XDG_DATA_HOME:-$HOME/.local/share}"
    dir="$share/boardcam"
    bin="$HOME/.local/bin"
    archive=
    case "${1:-}" in
        '') ;;
        --uninstall)
            [ -f "$dir/uninstall.sh" ] || fail "boardcam is not installed in $dir"
            exec sh "$dir/uninstall.sh" ;;
        --archive)
            archive="${2:-}"
            [ -f "$archive" ] || fail "no such file: $archive" ;;
        *) fail "unknown option $1" ;;
    esac
    [ "$(uname -s) $(uname -m)" = "Linux x86_64" ] || fail "this package is for Linux on x86_64 only"
    if [ -e "$dir" ] && [ ! -f "$dir/launcher.py" ]; then
        fail "$dir exists and is not a boardcam installation"
    fi

    mkdir -p "$share/applications" "$bin"
    tmp=$(mktemp -d "$share/boardcam-install.XXXXXX")
    trap 'rm -rf "$tmp"' EXIT
    trap 'exit 1' HUP INT TERM
    if [ -z "$archive" ]; then
        archive="$tmp/package.tar.gz"
        echo "Downloading $url"
        download "$url" "$archive"
    fi
    echo "$sha256  $archive" | sha256sum -c - >/dev/null || fail "wrong SHA-256 of $archive, nothing was installed"
    tar -xzf "$archive" -C "$tmp"
    [ -f "$tmp/boardcam/launcher.py" ] || fail "$archive is not a boardcam package"

    if [ -d "$dir" ]; then
        mv "$dir" "$tmp/previous"
    fi
    mv "$tmp/boardcam" "$dir"
    ln -sfn "$dir/boardcam" "$bin/boardcam"
    desktop_entry > "$share/applications/boardcam.desktop"

    echo "boardcam @VERSION@ is installed in $dir"
    case ":$PATH:" in
        *":$bin:"*) echo "Start: boardcam, or boardcam in the application menu." ;;
        *) echo "Start: $bin/boardcam, or boardcam in the application menu." ;;
    esac
    echo "If an older boardcam is still running, stop it and start it again."
    echo "Uninstall: $dir/uninstall.sh"

    if ! "$dir/openscad/AppRun" --version; then
        echo >&2
        echo "OpenSCAD does not start: this system lacks libraries that every desktop Linux has." >&2
        echo "Install the packages with these libraries, boardcam itself needs no reinstall:" >&2
        LD_LIBRARY_PATH="$dir/openscad/usr/lib" ldd "$dir/openscad/usr/bin/openscad" 2>&1 | grep 'not found' >&2 || true
        exit 1
    fi
}

main "$@"
