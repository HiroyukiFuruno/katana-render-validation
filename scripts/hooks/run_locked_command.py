from __future__ import annotations

import json
import os
import signal
import stat
import subprocess
import sys
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from pathlib import Path
from types import FrameType

from local_review_lock import review_lock
from local_review_state import ReviewError

ROOT = Path(__file__).resolve().parents[2]
TERMINAL_LOCK = Path(".moon/cache/krr-terminal-report.lock")
ROOT_PRODUCER_LOCK = Path("tmp/quality/standalone-performance-coverage/root-nextest-producer.lock")
PERFORMANCE_COVERAGE_MODE = "--performance-coverage"
PERFORMANCE_COVERAGE_COMMAND = ["just", "performance-harness-coverage-run"]
LOCK_CONTENTION_MESSAGE = (
    "another verification or update is active; retry after it finishes"
)
_SHARED_CAPACITY_BUILD = Path(__file__).resolve().parents[1] / "build"
_SHARED_NATIVE_PROCESS = Path(__file__).resolve().parents[1] / "native-process"


class _LockContentionError(ReviewError):
    pass


def _capacity_guard():
    build_scripts = str(_SHARED_CAPACITY_BUILD)
    if build_scripts not in sys.path:
        sys.path.insert(0, build_scripts)
    import cargo_capacity_guard
    expected = (_SHARED_CAPACITY_BUILD / "cargo_capacity_guard.py").resolve(strict=True)
    actual = Path(cargo_capacity_guard.__file__).resolve(strict=True)
    if actual != expected:
        raise RuntimeError("cargo capacity guard import escaped the shared validation source")
    return cargo_capacity_guard


@contextmanager
def _acquire_lock(path: Path) -> Iterator[None]:
    lock_stack = ExitStack()
    try:
        try:
            lock_stack.enter_context(review_lock(path))
        except ReviewError as error:
            raise _LockContentionError from error
        yield
    finally:
        lock_stack.close()


def _cargo_config_target(value: str) -> None:
    key, separator, raw = value.partition("=")
    if not separator or key.strip() != "build.target-dir":
        raise RuntimeError("unsupported cargo --config override for protected clean")
    raw = raw.strip()
    if len(raw) < 2 or raw[0] not in "\"'" or raw[-1] != raw[0]:
        raise RuntimeError("cargo --config build.target-dir requires a quoted path")


def _cargo_words(command_arguments: list[str]) -> tuple[list[str], int, list[str]] | None:
    raw_words = command_arguments[1:]
    words = _capacity_guard()._unwrap_cargo(raw_words)
    launcher = raw_words[: len(raw_words) - len(words)]
    if not words or Path(words[0]).name != "cargo":
        return None
    command_index = 1
    if command_index < len(words) and words[command_index].startswith("+"):
        command_index += 1
    if (command_index < len(words) and words[command_index].startswith("-")
            and "clean" in words[command_index + 1:]):
        raise RuntimeError("global Cargo options before clean are unsupported for protected clean")
    if command_index >= len(words) or words[command_index] != "clean":
        return None
    return words, command_index, launcher


def _cargo_target_directory(
    words: list[str], command_index: int, launcher: list[str], root: Path, *, metadata_output: dict[str, object] | None = None,
) -> Path:
    options = words[command_index + 1:]
    target_value = os.environ.get("CARGO_TARGET_DIR")
    explicit_target: str | None = None
    metadata_options: list[str] = []
    has_manifest_path = False
    index = 0
    while index < len(options):
        argument = options[index]
        if argument == "--target-dir":
            if index + 1 >= len(options):
                raise RuntimeError("cargo clean --target-dir requires a path")
            explicit_target = options[index + 1]
            index += 2
        elif argument.startswith("--target-dir="):
            explicit_target = argument.partition("=")[2]
            index += 1
        elif argument == "--config":
            if index + 1 >= len(options):
                raise RuntimeError("cargo clean --config requires a value")
            value = options[index + 1]
            _cargo_config_target(value)
            metadata_options.extend(("--config", value))
            index += 2
        elif argument.startswith("--config="):
            value = argument.partition("=")[2]
            _cargo_config_target(value)
            metadata_options.extend(("--config", value))
            index += 1
        elif argument == "--manifest-path":
            if index + 1 >= len(options):
                raise RuntimeError("cargo clean --manifest-path requires a path")
            metadata_options.extend(("--manifest-path", options[index + 1]))
            has_manifest_path = True
            index += 2
        elif argument.startswith("--manifest-path="):
            metadata_options.extend(("--manifest-path", argument.partition("=")[2]))
            has_manifest_path = True
            index += 1
        else:
            index += 1

    if explicit_target is not None and metadata_output is None:
        target_value = explicit_target
    elif explicit_target is not None or target_value is None or metadata_output is not None:
        metadata_environment = None
        if explicit_target is not None:
            explicit_path = Path(explicit_target)
            if not explicit_path.is_absolute():
                explicit_path = root / explicit_path
            metadata_environment = os.environ.copy()
            metadata_environment["CARGO_TARGET_DIR"] = str(explicit_path.resolve())
        metadata = subprocess.run(
            [*launcher, *words[:command_index], "metadata", "--offline", "--no-deps", "--format-version", "1",
             *metadata_options,
             *([] if has_manifest_path else ["--manifest-path", str(root / "Cargo.toml")])],
            cwd=root,
            check=False,
            capture_output=True,
            text=True,
            **({"env": metadata_environment} if metadata_environment is not None else {}),
        )
        if metadata.returncode != 0:
            raise RuntimeError("cargo metadata failed while resolving target")
        try:
            metadata_value = json.loads(metadata.stdout)
            target_value = metadata_value["target_directory"]
            if metadata_output is not None:
                metadata_output.clear()
                metadata_output.update(metadata_value)
        except (KeyError, TypeError, json.JSONDecodeError) as error:
            raise RuntimeError("cargo metadata returned no target directory") from error
        if not isinstance(target_value, str) or not target_value:
            raise RuntimeError("cargo metadata returned an invalid target directory")

    target = Path(target_value)
    if not target.is_absolute():
        target = root / target
    target = target.resolve()
    if _is_dev_profile_clean(words[command_index + 1:]) and not (target / "debug").is_symlink():
        target /= "debug"
    return target.resolve()


def _cargo_clean_target(command_arguments: list[str], root: Path) -> Path | None:
    parsed = _cargo_words(command_arguments)
    if parsed is None:
        return None
    words, command_index, launcher = parsed
    return _cargo_target_directory(words, command_index, launcher, root)


def _cargo_clean_roots(command_arguments: list[str], root: Path) -> tuple[Path, Path] | None:
    parsed = _cargo_words(command_arguments)
    if parsed is None:
        return None
    words, command_index, launcher = parsed
    metadata: dict[str, object] = {}
    target = _cargo_target_directory(words, command_index, launcher, root, metadata_output=metadata)
    target_base = Path(str(metadata["target_directory"])).resolve()
    build_value = metadata.get("build_directory", str(target))
    if not isinstance(build_value, str) or not build_value:
        raise RuntimeError("cargo metadata returned an invalid build directory")
    build = Path(build_value)
    if not build.is_absolute():
        build = root / build
    build = build.resolve()
    if build == target_base:
        build = target
    elif _is_dev_profile_clean(words[command_index + 1:]) and not (build / "debug").is_symlink():
        build /= "debug"
    return target, build


def _is_dev_profile_clean(options: list[str]) -> bool:
    selectors: list[str] = []
    index = 0
    while index < len(options):
        option = options[index]
        if option in ("--target-dir", "--config", "--manifest-path"):
            index += 2
        elif option.startswith(("--target-dir=", "--config=", "--manifest-path=")):
            index += 1
        else:
            selectors.append(option)
            index += 1
    return selectors in (["--profile", "dev"], ["--profile=dev"])


def _is_scoped_package_clean(command_arguments: list[str]) -> bool:
    parsed = _cargo_words(command_arguments)
    if parsed is None:
        return False
    words, command_index, _launcher = parsed
    options = words[command_index + 1:]
    if len(options) != 6 or options[:2] != ["--profile", "dev"]:
        return False
    return (options[2] == options[4] == "-p"
            and {options[3], options[5]} == {"katana-render-runtime", "katana-render-runtime-assets"})


def _stable_clean_path(path: Path) -> os.stat_result:
    if not path.is_absolute() or path.resolve(strict=True) != path:
        raise RuntimeError("clean plan contains a noncanonical or symbolic path")
    metadata = path.lstat()
    if not (stat.S_ISREG(metadata.st_mode) or stat.S_ISDIR(metadata.st_mode)):
        raise RuntimeError("clean plan contains an unsupported filesystem entry")
    return metadata


def _raise_walk_error(error: OSError) -> None:
    raise error


def _protected_clean_entries(references: list[str]) -> tuple[list[Path], set[tuple[int, int]]]:
    protected: list[Path] = []
    identities: set[tuple[int, int]] = set()
    for reference in references:
        path = Path(reference)
        details = _stable_clean_path(path)
        protected.append(path)
        identities.add((details.st_dev, details.st_ino))
        if stat.S_ISDIR(details.st_mode):
            for parent, directories, files in os.walk(path, followlinks=False, onerror=_raise_walk_error):
                for name in (*directories, *files):
                    child = Path(parent) / name
                    details = _stable_clean_path(child)
                    identities.add((details.st_dev, details.st_ino))
    return protected, identities


def _check_planned_directory_entries(planned: set[Path]) -> None:
    for path in planned:
        if path.is_dir():
            for parent, directories, files in os.walk(path, followlinks=False, onerror=_raise_walk_error):
                for name in (*directories, *files):
                    child = Path(parent) / name
                    _stable_clean_path(child)
                    if child not in planned:
                        raise RuntimeError("package clean plan omits a directory entry")


def _validate_package_clean_plan(command_arguments: list[str], root: Path, references: list[str]) -> None:
    target = root / "target"
    debug = target / "debug"
    _stable_clean_path(target)
    _stable_clean_path(debug)
    configured_target = Path(os.environ.get("CARGO_TARGET_DIR", str(target)))
    if not configured_target.is_absolute():
        configured_target = root / configured_target
    if configured_target != target or configured_target.resolve(strict=True) != target:
        raise RuntimeError("package clean requires the canonical repository target")
    protected, identities = _protected_clean_entries(references)
    try:
        result = subprocess.run([*command_arguments[1:], "--dry-run", "--verbose"], cwd=root,
                                check=False, shell=False, capture_output=True, text=True)
    except UnicodeError as error:
        raise RuntimeError("package clean dry-run output is not valid text") from error
    if result.returncode != 0 or not result.stdout or not result.stdout.endswith("\n"):
        raise RuntimeError("package clean dry-run failed or has no complete plan")
    planned: set[Path] = set()
    for line in result.stdout.splitlines():
        path = Path(line)
        if not line or str(path) != line or path == debug or not path.is_relative_to(debug):
            raise RuntimeError("package clean plan escaped the debug target")
        details = _stable_clean_path(path)
        if ((details.st_dev, details.st_ino) in identities
                or any(path == ref or path.is_relative_to(ref) or ref.is_relative_to(path) for ref in protected)):
            raise RuntimeError("package clean plan overlaps a protected reference")
        planned.add(path)
    if not planned:
        raise RuntimeError("package clean plan is empty")
    _check_planned_directory_entries(planned)


def _protected_clean_reference(command_arguments: list[str], root: Path) -> Path | None:
    collect_protected_references = _capacity_guard().collect_protected_references

    references = collect_protected_references(
        [], os.environ.get("CARGO_CAPACITY_PROTECTED_REFS"),
    )
    if _cargo_words(command_arguments) is None:
        return None
    if _is_scoped_package_clean(command_arguments):
        _validate_package_clean_plan(command_arguments, root.resolve(strict=True), references)
        return None
    if not references:
        return None
    roots = _cargo_clean_roots(command_arguments, root)
    if roots is None:
        return None
    target, build = roots
    for reference in references:
        path = Path(reference).resolve()
        if any(path == candidate or path.is_relative_to(candidate) for candidate in (target, build)):
            return path
    return None


def _native_process_proof():
    directory = str(_SHARED_NATIVE_PROCESS)
    if directory not in sys.path:
        sys.path.insert(0, directory)
    import process_proof

    expected = _SHARED_NATIVE_PROCESS / "process_proof.py"
    if Path(process_proof.__file__).resolve(strict=True) != expected:
        raise RuntimeError("native process proof import escaped the shared validation source")
    return process_proof


def _run_child(command: list[str], root: Path) -> int:
    process_proof = _native_process_proof()
    interrupted: int | None = None

    def request_stop(signum: int, _frame: FrameType | None) -> None:
        nonlocal interrupted
        if interrupted is None:
            interrupted = signum

    signals = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)
    handlers = {signum: signal.getsignal(signum) for signum in signals}
    try:
        for signum in signals:
            signal.signal(signum, request_stop)
        try:
            child = subprocess.Popen(command, cwd=root, start_new_session=True)
        except OSError as error:
            print(f"unable to run locked command: {error}", file=sys.stderr)
            return 128 + interrupted if interrupted is not None else 1
        while interrupted is None:
            try:
                code = child.wait(timeout=0.1)
            except subprocess.TimeoutExpired:
                continue
            if interrupted is None:
                return code
        while True:
            try:
                process_proof._close_measurement_group(child)
            except RuntimeError as error:
                print(f"locked command group is still being recovered: {error}", file=sys.stderr)
            else:
                return 128 + interrupted
    finally:
        for signum, handler in handlers.items():
            signal.signal(signum, handler)


def run_locked_command(
    arguments: list[str],
    lock_path: Path | None = None,
    root_producer_lock_path: Path | None = None,
    root: Path = ROOT,
) -> int:
    if lock_path is None:
        lock_path = root / TERMINAL_LOCK
    if root_producer_lock_path is None:
        root_producer_lock_path = root / ROOT_PRODUCER_LOCK
    if arguments and arguments[0] == PERFORMANCE_COVERAGE_MODE:
        if arguments != [PERFORMANCE_COVERAGE_MODE]:
            print(
                "usage: run_locked_command.py --performance-coverage",
                file=sys.stderr,
            )
            return 2
        root_producer_lock_path.parent.mkdir(parents=True, exist_ok=True)
        with _acquire_lock(root_producer_lock_path):
            return _run_child(PERFORMANCE_COVERAGE_COMMAND, root)

    protect_root_producer = bool(arguments) and arguments[0] == "--protect-root-producer"
    command_arguments = arguments[1:] if protect_root_producer else arguments
    if not command_arguments or command_arguments[0] != "--" or len(command_arguments) == 1:
        print(
            "usage: run_locked_command.py [--protect-root-producer] -- COMMAND [ARG ...]",
            file=sys.stderr,
        )
        return 2
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with ExitStack() as locks:
        locks.enter_context(_acquire_lock(lock_path))
        if protect_root_producer:
            # root coverageと同じ非待機ロックで、生成中の成果物をcleanから保護する。
            root_producer_lock_path.parent.mkdir(parents=True, exist_ok=True)
            locks.enter_context(_acquire_lock(root_producer_lock_path))
            try:
                protected_reference = _protected_clean_reference(command_arguments, root)
            except (OSError, RuntimeError) as error:
                print(f"refusing protected cargo clean: {error}", file=sys.stderr)
                return 1
            if protected_reference is not None:
                print(
                    f"refusing protected cargo clean; reserved reference is inside target: {protected_reference}",
                    file=sys.stderr,
                )
                return 1
        return _run_child(command_arguments[1:], root)


def _main(arguments: list[str], *, root: Path = ROOT) -> int:
    try:
        return run_locked_command(arguments, root=root)
    except _LockContentionError:
        print(LOCK_CONTENTION_MESSAGE, file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(_main(sys.argv[1:]))
