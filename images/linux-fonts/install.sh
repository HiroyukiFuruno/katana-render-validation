#!/usr/bin/env bash
set -euo pipefail
root=$(cd "$(dirname "$0")" && pwd)
image=${1:?Docker Hub archive digest required}
if [[ ! "$image" =~ ^docker\.io/[a-z0-9_-]+/katana-render-fonts@sha256:[0-9a-f]{64}$ ]]; then
    echo "Expected a katana-render-fonts archive digest" >&2
    exit 1
fi
test "$(uname -sm)" = "Linux x86_64"
if ! grep -qx 'ID=ubuntu' /etc/os-release || ! grep -Eq '^VERSION_ID="?26\.04"?$' /etc/os-release; then
    echo "Expected Ubuntu 26.04" >&2
    exit 1
fi
command -v fc-cache >/dev/null
command -v fc-match >/dev/null
scratch=$(mktemp -d)
trap 'rm -rf -- "$scratch"' EXIT
docker pull --platform linux/amd64 "$image"
bash "$root/extract.sh" "$image" "$scratch/packages"
bash "$root/install-packages.sh" "$scratch/packages"
