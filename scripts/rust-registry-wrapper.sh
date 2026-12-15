#!/bin/sh
# Cargo はローカルの crate にも同じ wrapper を呼ぶ。共有するのは registry 由来のライブラリだけ。
case "${CARGO_MANIFEST_DIR-}" in
    "$WORKSPACE_REGISTRY_SRC"/*/*) ;;
    *) exec "$@" ;;
esac
if [ -n "${CARGO_PRIMARY_PACKAGE-}" ]; then
    exec "$@"
fi
previous=
library=no
for arg do
    case "$arg" in
        incremental=*|-Cincremental=*|*instrument-coverage*) exec "$@" ;;
    esac
    case "$previous:$arg" in
        --crate-type:lib|--crate-type:rlib) library=yes ;;
    esac
    previous=$arg
done
if [ "$library" = yes ]; then
    # 通常ビルドでは、検証ごとに異なる coverage 専用パスを依存のキーに含めない。
    unset CARGO_LLVM_COV_TARGET_DIR CARGO_LLVM_COV_BUILD_DIR
    # 常駐サーバーが最初の検証終了時に消える TMPDIR を引き継がないようにする。
    export TMPDIR="${SCCACHE_DIR%/*}"
    exec "$WORKSPACE_SCCACHE" "$@"
fi
exec "$@"
