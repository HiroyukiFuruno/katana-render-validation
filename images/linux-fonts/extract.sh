#!/usr/bin/env bash
set -euo pipefail
image=${1:?font archive image required}
output=${2:?new folder required}
mkdir -m 700 "$output"
# イメージに入ったプログラムはホストで実行しない。
container=$(docker create --platform linux/amd64 --network none "$image" /bin/false)
trap 'docker rm "$container" >/dev/null' EXIT
cd "$output"
for name in fonts-ipafont-gothic fonts-ipafont-mincho fonts-noto-cjk; do
    docker cp "$container:/packages/$name.deb" "$name.deb"
    test -f "$name.deb" && test ! -L "$name.deb" || exit 1
done
