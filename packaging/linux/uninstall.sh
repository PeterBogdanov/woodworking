#!/bin/sh
# Removes boardcam. ~/boardcam-data (jobs, runs, own shapes, library edits) is not touched.
set -eu

main() {
    dir=$(dirname "$(readlink -f "$0")")
    if [ ! -f "$dir/launcher.py" ]; then
        echo "uninstall.sh: $dir is not a boardcam installation" >&2
        exit 1
    fi
    link="$HOME/.local/bin/boardcam"
    if [ "$(readlink -f "$link")" = "$dir/boardcam" ]; then
        rm -f "$link"
    fi
    rm -f "${XDG_DATA_HOME:-$HOME/.local/share}/applications/boardcam.desktop"
    rm -rf "$dir"
    echo "boardcam is removed. Your data stays in ~/boardcam-data."
    exit 0
}

main
