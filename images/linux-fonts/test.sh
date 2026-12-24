#!/usr/bin/env bash
set -euo pipefail
root=$(cd "$(dirname "$0")" && pwd)
source_dir=${1:?Ubuntu font package directory required}
mkdir -p "$root/../../tmp"
# Docker VM と共有されているワークスペース内だけで入力をマウントする。
tmp=$(mktemp -d "$root/../../tmp/font-check.XXXXXXXX")
tmp=$(cd "$tmp" && pwd -P)
tag="katana-render-fonts:test-${tmp##*.}"
cleanup() {
    rm -rf -- "$tmp"
    for image in "$tag-archives" "$tag"; do
        if docker image inspect "$image" >/dev/null 2>&1; then
            docker image rm "$image" >/dev/null
        fi
    done
}
trap cleanup EXIT
expect_rejection() {
    if "$@" > "$tmp/negative.log" 2>&1; then
        echo "Accepted invalid input" >&2
        exit 1
    fi
}
mkdir "$tmp/empty"
expect_rejection bash "$root/build.sh" "$tmp/empty" "$tag"
grep -q 'Expected one regular Ubuntu archive' "$tmp/negative.log"
expect_rejection bash "$root/install.sh" docker.io/owner/katana-render-fonts:latest
grep -q 'archive digest' "$tmp/negative.log"

bash "$root/build.sh" "$source_dir" "$tag"
bash "$root/extract.sh" "$tag-archives" "$tmp/out"
(cd "$tmp/out" && sha256sum -c "$root/packages.sha256")
if [[ ${2:-} == --check-runner ]]; then
    bash "$root/install-packages.sh" "$tmp/out"
fi
docker run --rm --platform linux/amd64 --network none \
    --mount "type=bind,src=$tmp/out,dst=/packages,readonly" \
    --mount "type=bind,src=$root,dst=/checks,readonly" ubuntu:26.04 bash -ec '
    dpkg -i /packages/*.deb
    bash /checks/verify.sh
    : > /usr/share/fonts/opentype/ipafont-gothic/ipag.ttf
    if bash /checks/verify.sh >/dev/null 2>&1; then exit 1; fi
'
printf 'corrupt' > "$tmp/out/fonts-noto-cjk.deb"
expect_rejection docker run --rm --platform linux/amd64 --network none \
    --mount "type=bind,src=$tmp/out,dst=/packages,readonly" \
    --mount "type=bind,src=$root,dst=/checks,readonly" ubuntu:26.04 bash /checks/install-packages.sh /packages
grep -q 'fonts-noto-cjk.deb: FAILED' "$tmp/negative.log"
echo "Installed image, native archives, missing package, mutable tag and corruption checks passed"
