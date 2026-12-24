#!/usr/bin/env bash
set -euo pipefail
root=$(cd "$(dirname "$0")" && pwd)
sha256sum --strict --check "$root/installed.sha256"
test "$(readlink -f /usr/share/fonts/truetype/fonts-japanese-gothic.ttf)" = /usr/share/fonts/opentype/ipafont-gothic/ipag.ttf
test "$(readlink -f /usr/share/fonts/truetype/fonts-japanese-mincho.ttf)" = /usr/share/fonts/opentype/ipafont-mincho/ipam.ttf
dpkg-query -W fonts-ipafont-gothic fonts-ipafont-mincho fonts-noto-cjk
