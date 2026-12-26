from __future__ import annotations

from typing import TYPE_CHECKING, TypedDict

if TYPE_CHECKING:
    from typing import TypeGuard


class MeasureRecord(TypedDict):
    started_at: str
    ended_at: str
    duration_seconds: int | float
    exit_code: int
    check_id: str
    invocation_count: int
    command: list[str]
    inputs: list[str]
    input_digest: str
    head_at_start: str
    head_at_end: str
    cwd: str
    dirty_at_start: bool | None
    os: str
    arch: str


def is_measure_record(value: object) -> TypeGuard[MeasureRecord]:
    if not isinstance(value, dict):
        return False
    string_fields = (
        "started_at",
        "ended_at",
        "check_id",
        "input_digest",
        "head_at_start",
        "head_at_end",
        "cwd",
        "os",
        "arch",
    )
    if any(not isinstance(value.get(field), str) for field in string_fields):
        return False
    duration = value.get("duration_seconds")
    if type(duration) not in (int, float):
        return False
    if type(value.get("exit_code")) is not int:
        return False
    if type(value.get("invocation_count")) is not int:
        return False
    command = value.get("command")
    inputs = value.get("inputs")
    if not isinstance(command, list) or not all(isinstance(item, str) for item in command):
        return False
    if not isinstance(inputs, list) or not all(isinstance(item, str) for item in inputs):
        return False
    if "dirty_at_start" not in value:
        return False
    dirty = value.get("dirty_at_start")
    return dirty is None or isinstance(dirty, bool)
