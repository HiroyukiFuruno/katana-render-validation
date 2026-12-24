#!/usr/bin/env bash
set -euo pipefail
root=$(cd "$(dirname "$0")" && pwd)
source_dir=${1:?Ubuntu font package directory required}
tag=${2:?local image name and tag required}
context=$(mktemp -d)
trap 'rm -rf -- "$context"' EXIT

for name in fonts-ipafont-gothic fonts-ipafont-mincho fonts-noto-cjk; do
    files=("$source_dir"/"$name"_*_all.deb)
    if [[ ${#files[@]} != 1 || ! -f ${files[0]} || -L ${files[0]} ]]; then
        echo "Expected one regular Ubuntu archive for $name" >&2
        exit 1
    fi
    cp "${files[0]}" "$context/$name.deb"
done
cp "$root"/{Dockerfile,packages.sha256,installed.sha256,verify.sh} "$context/"
cd "$context"
sha256sum -c packages.sha256
docker build --network none --platform linux/amd64 --target installed -t "$tag" .
docker run --rm --network none --platform linux/amd64 "$tag" bash /opt/katana-fonts/verify.sh
docker build --network none --platform linux/amd64 --target archives -t "$tag-archives" .
