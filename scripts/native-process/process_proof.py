"""POSIX-owned subprocess proof shared by renderer validation producers.

The process, process-group, raw-FD, and lifecycle semantics are copied from
the fixed KRR release producer.  HTML worker identity/projection is supplied
only by the owner when the worker mode is requested.
"""
from __future__ import annotations

import errno
import hashlib
import json
import os
import platform
import signal
import stat
import subprocess
import tempfile
import time
from contextlib import ExitStack
from pathlib import Path
from types import FrameType
from typing import BinaryIO, Callable, Iterable, Literal, Mapping, NamedTuple, Sequence, TypedDict, cast

JsonObject = dict[str, object]
WorkerProjection = Callable[[Mapping[str, str]], JsonObject]
WorkerIdentity = Callable[[str], JsonObject]
MeasurementRole = Literal["tool-query", "metadata", "preflight", "build", "worker"]
MEASUREMENT_LIMITS: dict[MeasurementRole, float] = {
    "tool-query": 30, "metadata": 120, "preflight": 120, "build": 1800, "worker": 60,
}
MEASUREMENT_CLEANUP_SECONDS = 10.0
MEASUREMENT_TERM_SECONDS = 2.0


def require(ok: bool, message: str) -> None:
    if not ok:
        raise ValueError(message)


def sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _object(value: object, label: str) -> JsonObject:
    if not isinstance(value, dict) or any(not isinstance(key, str) for key in value):
        raise ValueError(f"{label} must be an object")
    return cast(JsonObject, value)


def _array(value: object, label: str) -> list[object]:
    if not isinstance(value, list):
        raise ValueError(f"{label} must be an array")
    return cast("list[object]", value)


def _text(value: object, label: str) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{label} must be text")
    return value


def _integer(value: object, label: str) -> int:
    if type(value) is not int:
        raise ValueError(f"{label} must be an integer")
    return value


def unique_object(pairs: list[tuple[str, object]]) -> JsonObject:
    result = dict(pairs)
    require(len(result) == len(pairs), "duplicate JSON keys")
    return result


def read_json(path: Path) -> JsonObject:
    return _object(json.loads(path.read_bytes(), object_pairs_hook=unique_object), "JSON document")


class FilePin(TypedDict):
    path: str
    sha256: str


def encoded(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


def write(path: Path, value: object) -> FilePin:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(encoded(value))
    return {"path": str(path.resolve()), "sha256": sha256(path)}


def _environment_sha256(environment: Mapping[str, str]) -> str:
    canonical = json.dumps(dict(environment), sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode()).hexdigest()


def _measurement_exit(process: subprocess.Popen[bytes]) -> bool:
    observed: object = process.poll()
    if observed is None:
        return False
    _integer(observed, "measurement exit code")
    return True


def _signal_interruption(signum: int) -> BaseException:
    if signum == signal.SIGINT:
        return KeyboardInterrupt()
    return InterruptedError(f"measurement interrupted by signal {signum}")


def _measurement_group_exists(pid: int) -> bool:
    try:
        os.killpg(pid, 0)
    except ProcessLookupError:
        return False
    return True


def _close_measurement_group(process: subprocess.Popen[bytes], deadline: float | None = None) -> list[str]:
    deadline = min(time.monotonic() + MEASUREMENT_CLEANUP_SECONDS,
                   deadline if deadline is not None else float("inf"))
    failures: list[BaseException] = []
    exited_signal_errors: list[str] = []

    def record_signal_error(error: PermissionError) -> None:
        # Darwinはzombieをgroup signal対象から除き、対象0件でもEPERMを返す。
        # reap後の消滅確認まで成功にはせず、この観測もraw記録へ残す。
        if platform.system() == "Darwin" and error.errno == errno.EPERM and _measurement_exit(process):
            exited_signal_errors.append(repr(error))
        else:
            failures.append(error)

    try:
        try:
            os.killpg(process.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        except PermissionError as error:
            record_signal_error(error)
        term_deadline = min(deadline, time.monotonic() + MEASUREMENT_TERM_SECONDS)
        while time.monotonic() < term_deadline and not _measurement_exit(process):
            time.sleep(min(0.01, max(0.0, term_deadline - time.monotonic())))
    except BaseException as error:
        failures.append(error)
    # 親のexitだけで孫を残さず、起動時に固定した専用groupへ送る。
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    except PermissionError as error:
        try:
            record_signal_error(error)
        except BaseException as observation_error:
            failures.append(observation_error)
    except BaseException as error:
        failures.append(error)
    # group観測・signalの失敗でも、直接所有するchildの回収を必ず試す。
    try:
        process.kill()
        process.wait(timeout=max(0.0, deadline - time.monotonic()))
    except BaseException as error:
        failures.append(error)
    # 最後のsignal後は残存を観測するだけとし、観測失敗は受入不可にする。
    try:
        last_probe_error: PermissionError | None = None
        while True:
            try:
                if not _measurement_group_exists(process.pid):
                    break
            except PermissionError as error:
                # 孫のzombieもinitによるreapまでEPERMになり得る。消滅へ読み替えない。
                last_probe_error = error
                note = "group observation: " + repr(error)
                if note not in exited_signal_errors:
                    exited_signal_errors.append(note)
            if time.monotonic() >= deadline:
                raise RuntimeError("measurement process group did not close before cleanup deadline") from last_probe_error
            time.sleep(min(0.01, max(0.0, deadline - time.monotonic())))
    except BaseException as error:
        failures.append(error)
    if failures:
        raise RuntimeError("measurement cleanup failed: " + "; ".join(repr(error) for error in failures)) from failures[0]
    return exited_signal_errors


def native_raw_fd_observer_path() -> Path:
    require(platform.system() in ("Darwin", "Linux"), "native raw FD observer platform unsupported")
    path = Path("/usr/sbin/lsof" if platform.system() == "Darwin" else "/usr/bin/lsof").resolve(strict=True)
    require(path.name == "lsof" and path.is_file() and path.stat().st_mode & 0o111 != 0,
                 "native raw FD observer executable unavailable")
    return path


def _writable_raw_holders(raw: bytes, identities: list[tuple[int, int]]) -> list[JsonObject]:
    holders: list[JsonObject] = []
    pid = group = 0
    record: dict[str, str] = {}

    def flush() -> None:
        if record:
            require(all(key in record for key in ("D", "i", "f", "t")), "raw FD observer fields missing")
            pair = (int(record["D"], 16), int(record["i"]))
            require(pair in identities and record["t"] == "REG", "raw FD observer identity differs")
            access = record.get("a", "unknown")
            # lsofのtxtは実行イメージのmappingであり、書込み可能な数値FDではない。
            text_mapping = record["f"] == "txt" and access.strip() == ""
            if access != "r" and not text_mapping:
                holders.append({"pid": pid, "processGroupId": group,
                                "descriptor": record["f"], "access": access})
    for line in raw.decode("ascii").splitlines():
        require(bool(line), "empty raw FD observer field")
        key, value = line[0], line[1:]
        if key == "p":
            flush()
            record = {}
            pid = int(value)
            group = 0
        elif key == "g":
            group = int(value)
        elif key == "f":
            flush()
            record = {"f": value}
        else:
            require(key in ("a", "t", "D", "i") and key not in record, "unknown/duplicate raw FD field")
            record[key] = value
    flush()
    return holders


def _native_raw_fd_closure(paths: tuple[Path, Path], identities: list[tuple[int, int]],
                           cwd: Path | None, env: Mapping[str, str] | None,
                           attempt: str, deadline: float, *,
                           project_environment: bool = False,
                           worker_environment_projection: WorkerProjection | None = None) -> JsonObject:
    if env is None or cwd is None:
        raise ValueError("native observer needs exact cwd/environment")
    environment = dict(env)
    if project_environment:
        if worker_environment_projection is None:
            raise ValueError("worker environment projection missing")
        projection = worker_environment_projection(environment)
    else:
        projection = None
    require([(path.stat().st_dev, path.stat().st_ino) for path in paths] == identities,
                 "native raw file identity changed")
    tool = native_raw_fd_observer_path()
    pin: JsonObject = {"path": str(tool), "sha256": sha256(tool), "size": tool.stat().st_size}
    argv = [str(tool), "-nP", "-FpgfatiD", "--", *(str(path) for path in paths)]
    stdout, stderr = paths[0].parent / "native-fd-stdout.raw", paths[0].parent / "native-fd-stderr.raw"
    process: subprocess.Popen[bytes] | None = None
    closed = False
    started = time.time_ns()
    remaining = deadline - time.monotonic() - 2 * MEASUREMENT_TERM_SECONDS
    require(remaining > 0, "native FD observation cleanup deadline exceeded")
    with stdout.open("xb") as out, stderr.open("xb") as err:
        try:
            process = subprocess.Popen(argv, cwd=cwd, env=environment, stdout=out, stderr=err, start_new_session=True)
            identity: JsonObject = {"pid": process.pid, "parentPid": os.getpid(),
                "sessionId": os.getsid(process.pid), "processGroupId": os.getpgid(process.pid)}
            require(identity["sessionId"] == process.pid == identity["processGroupId"], "native FD observer group differs")
            process.wait(timeout=remaining)
        finally:
            if process is not None:
                _close_measurement_group(process, deadline)
                closed = True
    require(process is not None and closed and process.returncode in (0, 1), "native FD observer failed")
    require(not stderr.read_bytes(), "native FD observer coverage is unknown")
    require({"path": str(tool), "sha256": sha256(tool), "size": tool.stat().st_size} == pin,
                 "native FD observer tool changed")
    require(dict(env) == environment and (projection is None
                 or (worker_environment_projection is not None
                     and worker_environment_projection(environment) == projection)),
                 "native FD observer environment changed")
    environment_sha = _environment_sha256(environment)
    return {"schema": "krr-native-raw-fd-closure-v2" if project_environment else "krr-native-raw-fd-closure-v1",
        "toolBefore": pin, "toolAfter": pin,
        "argv": argv, "cwd": str(cwd), "attemptToken": attempt,
        **({"environmentProjection": projection} if project_environment else {"environment": environment}),
        "environmentSha256": environment_sha, "identity": identity,
        "actualExit": process.returncode, "startedNs": str(started), "endedNs": str(time.time_ns()),
        "reaped": True, "groupClosed": True, "rawFdsClosed": out.closed and err.closed,
        "runLimitSeconds": remaining, "cleanupLimitSeconds": MEASUREMENT_CLEANUP_SECONDS,
        "stdout": {"path": str(stdout), "sha256": sha256(stdout), "size": stdout.stat().st_size},
        "stderr": {"path": str(stderr), "sha256": sha256(stderr), "size": stderr.stat().st_size},
        "rawIdentities": [{"device": dev, "inode": ino} for dev, ino in identities],
        "holders": _writable_raw_holders(stdout.read_bytes(), identities), "descendantClosureProved": False}


def _measurement_command(args: Sequence[str], *, role: MeasurementRole, log_directory: Path,
                         cwd: Path | None = None, env: Mapping[str, str] | None = None,
                         check: bool = True, input_bytes: bytes | None = None,
                         lifecycle_sink: Callable[[Path], None] | None = None,
                         native_attempt_token: str | None = None,
                         runtime_execution_sink: Callable[[JsonObject], None] | None = None,
                         interaction: Callable[[subprocess.Popen[bytes], Path, float], None] | None = None,
                         worker_environment_projection: WorkerProjection | None = None,
                         worker_runtime_identity: WorkerIdentity | None = None,
                         ) -> subprocess.CompletedProcess[bytes]:
    require(os.name == "posix", "POSIX measurement ownership required")
    require(role in MEASUREMENT_LIMITS, "unknown measurement command role")
    require(interaction is None or (role == "worker" and input_bytes is None),
                 "interactive measurement requires worker without fixed input")
    log_directory.mkdir(parents=True, exist_ok=True)
    require(not log_directory.is_symlink(), "measurement raw directory must not be a symlink")
    folder = Path(tempfile.mkdtemp(prefix=f"{role}-", dir=log_directory))
    stdout_path, stderr_path = folder / "stdout.raw", folder / "stderr.raw"
    process: subprocess.Popen[bytes] | None = None
    result: subprocess.CompletedProcess[bytes] | None = None
    primary: BaseException | None = None
    cleanup_failure: BaseException | None = None
    cleanup_errors: list[BaseException] = []
    lifecycle_failure: BaseException | None = None
    started = time.monotonic()
    closed = False
    raw_closed = False
    identity: JsonObject = {}
    previous_mask: Iterable[int] | None = None
    previous_handlers: dict[int, Callable[[int, FrameType | None], object] | int | None] = {}
    pending: list[int] = []
    signal_observations: list[str] = []
    raw_identities: list[tuple[int, int]] = []
    native_closure: JsonObject | None = None
    cleanup_deadline: float | None = None
    runtime_before: JsonObject | None = None
    runtime_environment: JsonObject | None = None
    runtime_execution: JsonObject | None = None
    runtime_after: JsonObject | None = None
    runtime_failure: BaseException | None = None

    def interrupted(signum: int, frame: FrameType | None) -> None:
        del frame
        pending.append(signum)

    try:
        with ExitStack() as stack:
            stdout = stack.enter_context(stdout_path.open("xb"))
            stderr = stack.enter_context(stderr_path.open("xb"))
            if native_attempt_token is not None:
                raw_identities = [(os.fstat(handle.fileno()).st_dev, os.fstat(handle.fileno()).st_ino)
                                  for handle in (stdout, stderr)]
            stdin: int | BinaryIO = subprocess.DEVNULL
            if interaction is not None:
                stdin = subprocess.PIPE
            if input_bytes is not None:
                input_file = stack.enter_context(tempfile.TemporaryFile(mode="w+b"))
                input_file.write(input_bytes)
                input_file.flush()
                input_file.seek(0)
                require(stat.S_ISREG(os.fstat(input_file.fileno()).st_mode),
                             "measurement input FD must be regular")
                stdin = input_file
            require(stat.S_ISREG(os.fstat(stdout.fileno()).st_mode)
                         and stat.S_ISREG(os.fstat(stderr.fileno()).st_mode), "measurement raw FDs must be regular")
            try:
                # spawn中は例外を保留し、子へblocked signal maskを継承させない。
                for signum in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
                    previous_handlers[signum] = signal.signal(signum, interrupted)
                popen_env = env
                if runtime_execution_sink is not None:
                    require(role == "worker" and bool(args) and env is not None,
                                 "runtime execution requires a worker environment")
                    if env is None:
                        raise ValueError("runtime execution environment missing")
                    if worker_environment_projection is None or worker_runtime_identity is None:
                        raise ValueError("worker runtime observation callbacks missing")
                    popen_env = dict(env)
                    runtime_environment = worker_environment_projection(popen_env)
                    runtime_before = worker_runtime_identity(args[0])
                process = subprocess.Popen(list(args), cwd=cwd, env=popen_env, stdin=stdin,
                                           stdout=stdout, stderr=stderr, start_new_session=True)
                identity = {"pid": process.pid, "parentPid": os.getpid(),
                            "sessionId": os.getsid(process.pid), "processGroupId": os.getpgid(process.pid),
                            "spawnObservedMonotonic": time.monotonic(),
                            "observationLimit": "trusted dedicated session/group; non-atomic PID observations"}
                require(identity["sessionId"] == process.pid and identity["processGroupId"] == process.pid,
                             "measurement process ownership differs")
                deadline = started + MEASUREMENT_LIMITS[role]
                while True:
                    if pending:
                        pending_signum = pending.pop(0)
                        signal_observations.append(f"signal {pending_signum} received while command was active")
                        raise _signal_interruption(pending_signum)
                    if time.monotonic() >= deadline:
                        raise subprocess.TimeoutExpired(list(args), MEASUREMENT_LIMITS[role])
                    if interaction is not None:
                        interaction(process, stdout_path, deadline)
                    if _measurement_exit(process):
                        if interaction is not None:
                            interaction(process, stdout_path, deadline)
                        break
                    time.sleep(min(0.01, max(0.0, deadline - time.monotonic())))
            except BaseException as error:
                primary = error
            finally:
                cleanup_deadline = time.monotonic() + MEASUREMENT_CLEANUP_SECONDS
                if process is not None:
                    if process.stdin is not None:
                        try:
                            process.stdin.close()
                        except BaseException as error:
                            cleanup_errors.append(error)
                    try:
                        previous_mask = signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGINT, signal.SIGTERM, signal.SIGHUP})
                    except BaseException as error:
                        cleanup_errors.append(error)
                    try:
                        signal_observations.extend(_close_measurement_group(process, cleanup_deadline))
                        closed = True
                    except BaseException as error:
                        cleanup_errors.append(error)
        raw_closed = True
        if native_attempt_token is not None:
            raw_closed = False
            try:
                if cleanup_deadline is None:
                    raise ValueError("native cleanup deadline missing")
                native_closure = _native_raw_fd_closure((stdout_path, stderr_path), raw_identities,
                                                       cwd, env, native_attempt_token, cleanup_deadline,
                                                       project_environment=runtime_execution_sink is not None,
                                                       worker_environment_projection=worker_environment_projection)
                require(native_closure["holders"] == [], "native raw output has unknown writable holders; no unknown PID is signalled")
                raw_closed = True
            except BaseException as error:
                cleanup_errors.append(error)
                if primary is None:
                    primary = error
        mask_to_restore = previous_mask
        if mask_to_restore is not None:
            try:
                signal.pthread_sigmask(signal.SIG_SETMASK, mask_to_restore)
                previous_mask = None
            except BaseException as error:
                cleanup_errors.append(error)
                try:
                    signal.pthread_sigmask(signal.SIG_SETMASK, mask_to_restore)
                    previous_mask = None
                except BaseException as retry_error:
                    cleanup_errors.append(retry_error)
        if pending:
            signal_observations.extend(f"signal {pending_signum} deferred until cleanup completed"
                                       for pending_signum in pending)
            if primary is None:
                primary = _signal_interruption(pending[0])
            pending.clear()
        if runtime_execution_sink is not None and process is not None and closed:
            try:
                if runtime_before is None or runtime_environment is None or worker_runtime_identity is None:
                    raise ValueError("worker runtime observation missing")
                runtime_after = worker_runtime_identity(args[0])
                require(runtime_before == runtime_after, "worker runtime identity changed")
            except BaseException as error:
                runtime_failure = error
                if primary is None:
                    primary = error
        if primary is None:
            if process is None or not closed:
                raise ValueError("measurement process closure missing")
            returncode = _integer(process.returncode, "measurement exit code")
            result = subprocess.CompletedProcess(list(args), returncode,
                stdout_path.read_bytes() if interaction is None else b"",
                stderr_path.read_bytes() if interaction is None else b"")
            if check:
                result.check_returncode()
    except BaseException as error:
        if primary is None:
            primary = error
        else:
            cleanup_errors.append(error)
    finally:
        if previous_mask is not None:
            try:
                signal.pthread_sigmask(signal.SIG_SETMASK, previous_mask)
                previous_mask = None
            except BaseException as error:
                cleanup_errors.append(error)
        if cleanup_errors:
            cleanup_failure = RuntimeError(
                "measurement cleanup failed: " + "; ".join(repr(error) for error in cleanup_errors)
            )
        if runtime_execution_sink is not None:
            runtime_execution = {"schema": "krr-html-worker-runtime-execution-v1",
                                 "binaryIdentityBefore": runtime_before,
                                 "binaryIdentityAfter": runtime_after,
                                 **(runtime_environment if runtime_environment is not None else {})}
            runtime_error = runtime_failure
            if runtime_error is None and (runtime_before is None or runtime_after is None):
                runtime_error = primary if primary is not None else ValueError("runtime observation incomplete")
            if runtime_error is not None:
                runtime_execution["observationErrorType"] = type(runtime_error).__name__
        try:
            write(folder / "lifecycle.json", {
                "schema": "krr-performance-command-lifecycle-v1", "argv": list(args), "role": role,
                "cwd": str(cwd) if cwd is not None else None, "identity": identity,
                "runLimitSeconds": MEASUREMENT_LIMITS[role], "cleanupLimitSeconds": MEASUREMENT_CLEANUP_SECONDS,
                "elapsedSeconds": time.monotonic() - started, "groupClosed": closed,
                "rawFdsClosed": raw_closed,
                "exitCode": process.returncode if process is not None else None,
                "failure": repr(primary) if primary is not None else None,
                "cleanupFailure": repr(cleanup_failure) if cleanup_failure is not None else None,
                "exitedLeaderSignalObservations": signal_observations,
                "raw": [{"path": str(path), "sha256": sha256(path) if closed else None}
                        for path in (stdout_path, stderr_path)],
                **({"runtimeExecution": runtime_execution} if runtime_execution is not None else {}),
                **({"nativeRawFdClosure": native_closure, "descendantClosureProved": False}
                   if native_attempt_token is not None else {}),
            })
            if lifecycle_sink is not None:
                lifecycle_sink(folder / "lifecycle.json")
            if runtime_execution_sink is not None and runtime_execution is not None:
                runtime_execution_sink(runtime_execution)
        except BaseException as error:
            lifecycle_failure = error
        finally:
            for restored_signum, handler in previous_handlers.items():
                signal.signal(restored_signum, handler)
            if pending and primary is None:
                # lifecycle.jsonの記録境界後の割込みは記録を書き換えず、呼出元へ必ず伝える。
                pending_signum = pending.pop(0)
                signal_observations.append(f"signal {pending_signum} received while lifecycle was being recorded")
                primary = _signal_interruption(pending_signum)
    if cleanup_failure is not None or lifecycle_failure is not None:
        failures = [label + ": " + repr(error) for label, error in (
            ("primary", primary), ("cleanup", cleanup_failure), ("lifecycle record", lifecycle_failure)
        ) if error is not None]
        message = "measurement cleanup failed" if cleanup_failure is not None else "measurement lifecycle record write failed"
        raise RuntimeError(message + "; " + "; ".join(failures)) from primary or cleanup_failure or lifecycle_failure
    if primary is not None:
        if isinstance(primary, subprocess.TimeoutExpired) and closed and interaction is None:
            primary.output, primary.stderr = stdout_path.read_bytes(), stderr_path.read_bytes()
        raise primary
    if result is None:
        raise ValueError("measurement result missing")
    return result


class NativeCliCommandEvidence(NamedTuple):
    observation: JsonObject
    lifecycle: JsonObject


def observe_native_cli_command(args: Sequence[str], *, role: MeasurementRole,
                               log_directory: Path, cwd: Path, env: Mapping[str, str],
                               attempt_token: str, label: str,
                               check: bool = True) -> NativeCliCommandEvidence:
    """CLI専用producerへ、既存ownerが閉じたraw記録だけを返す。"""
    require(role in ("tool-query", "metadata", "preflight", "build"),
                 "native CLI command role differs")
    require(len(attempt_token) == 64 and all(c in "0123456789abcdef" for c in attempt_token),
                 "native CLI attempt token differs")
    paths: list[Path] = []
    started = time.time_ns()
    result = _measurement_command(args, role=role, log_directory=log_directory, cwd=cwd,
                                  env=env, check=check, lifecycle_sink=paths.append,
                                  native_attempt_token=attempt_token)
    ended = time.time_ns()
    require(len(paths) == 1, "native CLI lifecycle must be unique")
    lifecycle_path = paths[0]
    lifecycle = _object(read_json(lifecycle_path), "native CLI lifecycle")
    require(lifecycle.get("groupClosed") is True and lifecycle.get("rawFdsClosed") is True
                 and lifecycle.get("failure") is None and lifecycle.get("cleanupFailure") is None
                 and lifecycle.get("exitCode") == result.returncode,
                 "native CLI command closure differs")
    require(not check or result.returncode == 0, "native CLI command failed")
    identity = _object(lifecycle["identity"], "native CLI process identity")
    raw = [_object(row, "native CLI raw") for row in _array(lifecycle["raw"], "raw")]
    pins: list[JsonObject] = []
    for row in raw:
        path = Path(_text(row["path"], "native CLI raw path"))
        require(sha256(path) == row["sha256"], "native CLI raw changed")
        pins.append({"path": str(path), "sha256": row["sha256"], "size": path.stat().st_size})
    require(len(pins) == 2 and result.stdout == Path(str(pins[0]["path"])).read_bytes()
                 and result.stderr == Path(str(pins[1]["path"])).read_bytes(), "native CLI raw bytes differ")
    environment = dict(env)
    return NativeCliCommandEvidence({"argv": list(args), "stdout": pins[0], "stderr": pins[1],
        "label": label, "cwd": str(cwd), "attemptToken": attempt_token,
        "environment": environment, "environmentSha256": _environment_sha256(environment),
        "pid": identity["pid"], "actualExit": result.returncode,
        "startedNs": str(started), "endedNs": str(ended),
        "reaped": True, "errors": []},
        {"path": str(lifecycle_path), "sha256": sha256(lifecycle_path),
         "size": lifecycle_path.stat().st_size})
