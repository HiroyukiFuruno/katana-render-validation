"""Use the same Java installation for the launcher and the embedded JVM."""

from __future__ import annotations

import hashlib
from pathlib import Path
import shutil


def _runtime(env: dict[str, str]) -> tuple[Path, Path, Path]:
    program = shutil.which("java", path=env.get("PATH", ""))
    if not program:
        raise ValueError("missing java launcher")
    try:
        launcher = Path(program).resolve(strict=True)
        if launcher.parts[-2:] != ("bin", "java") or not launcher.is_file():
            raise ValueError("expected a Java installation with bin/java")
        home = launcher.parent.parent
        library = (home / "lib/server/libjvm.dylib").resolve(strict=True)
    except (OSError, RuntimeError) as exc:
        raise ValueError("cannot locate the selected JVM") from exc
    if not library.is_relative_to(home) or not library.is_file():
        raise ValueError("JVM does not belong to the selected Java installation")
    return home, launcher, library


def bind_java_home(env: dict[str, str]) -> None:
    # PlantUMLはjavaを起動せず、JAVA_HOMEから直接libjvmを読み込む。
    home, _, _ = _runtime(env)
    env["JAVA_HOME"] = str(home)


def java_runtime_identity(env: dict[str, str]) -> str:
    home, launcher, library = _runtime(env)
    if env.get("JAVA_HOME") != str(home):
        raise ValueError("Java launcher and embedded JVM must share JAVA_HOME")
    digest = hashlib.sha256()
    for path in (launcher, library):
        with path.open("rb") as stream:
            digest.update(hashlib.file_digest(stream, "sha256").digest())
    return digest.hexdigest()
