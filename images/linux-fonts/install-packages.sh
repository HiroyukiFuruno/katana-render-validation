#!/usr/bin/env bash
set -euo pipefail
root=$(cd "$(dirname "$0")" && pwd)
cd "${1:?package directory required}"
sha256sum --strict --check "$root/packages.sha256"
sudo dpkg --install fonts-ipafont-gothic.deb fonts-ipafont-mincho.deb fonts-noto-cjk.deb
bash "$root/verify.sh"
fc-cache
fc-match -f '%{file}\n' 'Noto Sans CJK JP' | grep -Fx /usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc
fc-match -f '%{file}\n' 'Noto Serif CJK JP' | grep -Fx /usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc
