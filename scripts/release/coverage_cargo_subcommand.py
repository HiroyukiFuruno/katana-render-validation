"""Resolve the CLI that Cargo actually invokes for a coverage subcommand."""

from pathlib import Path
import os
import shutil
import subprocess


def inspect_cargo_subcommand(name: str, cwd: Path, *, timeout: int) -> tuple[Path, subprocess.CompletedProcess[str]]:
    home = Path(os.environ.get("CARGO_HOME") or Path.home() / ".cargo")
    home_bin = cwd / home / "bin"
    directories = [Path(directory) for directory in os.environ["PATH"].split(os.pathsep)] if "PATH" in os.environ else []
    # Cargo searches its home first unless that exact directory already appears in PATH.
    if home_bin not in directories:
        directories.insert(0, home_bin)
    lookup = os.pathsep.join(str(cwd / directory) for directory in directories)
    executable = shutil.which(f"cargo-{name}", path=lookup)
    if executable is None:
        raise ValueError("required Cargo subcommand executable is unavailable")
    physical = Path(executable).resolve(strict=True)
    result = subprocess.run(["cargo", name, "--version"], cwd=cwd, text=True, capture_output=True,
                            check=False, timeout=timeout)
    if result.returncode != 0 or "is shadowing an external subcommand" in result.stderr:
        raise ValueError("Cargo did not execute the required external subcommand")
    return physical, result
