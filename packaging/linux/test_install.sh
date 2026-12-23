#!/bin/sh
# Installs the built package in a clean Ubuntu container as an ordinary user, tests it and removes it.
# Run by .github/workflows/release.yml as root in the container; the project is mounted in /src.
#
# There is no Python in the container. The packages below are the system libraries the OpenSCAD AppImage
# leaves to the system; a desktop installation has them.
set -eu

apt-get update -q
DEBIAN_FRONTEND=noninteractive apt-get install -q -y --no-install-recommends \
    curl ca-certificates \
    libgl1 libegl1 libopengl0 libglx0 libx11-6 libx11-xcb1 libxcb1 libice6 libsm6 \
    libfontconfig1 libfreetype6 libharfbuzz0b libfribidi0 libgmp10 libusb-1.0-0 libexpat1 libuuid1 zlib1g
if command -v python3; then
    echo "test_install.sh: Python in the container, the test would prove nothing" >&2
    exit 1
fi

useradd -m user
cat > /home/user/test.sh <<'TEST'
set -eu
cd "$HOME"
echo "--- install"
sh /src/dist/install.sh --archive /src/dist/boardcam-linux-x86_64.tar.gz
installed="$HOME/.local/share/boardcam"
echo "--- doctor"
"$HOME/.local/bin/boardcam" doctor
echo "--- smoke test"
"$installed/python/bin/python3" -I -B /src/packaging/smoke.py "$installed"

echo "--- update over the installed copy"
mkdir -p "$HOME/boardcam-data/jobs"
echo '{}' > "$HOME/boardcam-data/jobs/keep.json"
sh /src/dist/install.sh --archive /src/dist/boardcam-linux-x86_64.tar.gz
test -x "$HOME/.local/bin/boardcam"

echo "--- uninstall"
sh /src/dist/install.sh --uninstall
test ! -e "$installed"
test ! -e "$HOME/.local/bin/boardcam"
test ! -e "$HOME/.local/share/applications/boardcam.desktop"
test -f "$HOME/boardcam-data/jobs/keep.json"
test -z "$(ls "$HOME/.local/share" | grep boardcam)"
TEST
su user -c 'sh /home/user/test.sh'
