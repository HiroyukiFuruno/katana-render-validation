"""Safely evaluate Cargo target predicates against rustc's cfg projection."""

from __future__ import annotations

from dataclasses import dataclass
import re


_TARGET = re.compile(r"[A-Za-z0-9_]+(?:-[A-Za-z0-9_]+)+\Z")
_TARGET_NAME = re.compile(r"[A-Za-z0-9_.-]+\Z")
_IDENTIFIER = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\Z")
_SINGLE_CFG_VALUES = frozenset({
    "panic", "target_abi", "target_arch", "target_endian", "target_env",
    "target_os", "target_pointer_width", "target_vendor",
})


@dataclass(frozen=True)
class CargoTargetCfg:
    """Immutable target and cfg facts captured from one rustc invocation."""

    target: str
    cfg_names: frozenset[str]
    cfg_values: tuple[tuple[str, str], ...]

    @classmethod
    def from_rustc(cls, target: str, output: str) -> "CargoTargetCfg":
        if not isinstance(target, str) or _TARGET.fullmatch(target) is None:
            raise ValueError("invalid Rust target triple")
        if not isinstance(output, str):
            raise ValueError("rustc cfg output must be text")
        names: set[str] = set()
        values: set[tuple[str, str]] = set()
        keys: set[str] = set()
        for raw in output.splitlines():
            line = raw.strip()
            if not line:
                continue
            name, value = _parse_cfg_atom(line)
            if value is None:
                if name in names:
                    raise ValueError("duplicate rustc cfg atom")
                names.add(name)
            else:
                if (name, value) in values or (name in _SINGLE_CFG_VALUES and name in keys):
                    raise ValueError("duplicate rustc cfg value")
                values.add((name, value))
                keys.add(name)
        if not {"target_arch", "target_os"}.issubset(keys):
            raise ValueError("rustc did not print the target architecture and OS")
        return cls(target, frozenset(names), tuple(sorted(values)))

    def includes(self, predicate: str) -> bool:
        """Return whether a safe Cargo target predicate matches this context."""
        if not isinstance(predicate, str):
            raise ValueError("target predicate must be text")
        if predicate == "":
            return True
        if _TARGET_NAME.fullmatch(predicate) is not None:
            return predicate == self.target
        if not predicate.startswith("cfg(") or not predicate.endswith(")") or len(predicate) > 8192:
            raise ValueError("invalid Cargo target predicate")
        parser = _PredicateParser(predicate[4:-1], self)
        result = parser.parse(0)
        parser.finish()
        return result

    def _atom(self, name: str, value: str | None) -> bool:
        if value is None:
            return name in self.cfg_names
        return (name, value) in self.cfg_values


def _parse_cfg_atom(source: str) -> tuple[str, str | None]:
    parser = _PredicateParser(source, None)
    name = parser.identifier()
    parser.skip()
    if parser.take("="):
        parser.skip()
        value = parser.string()
        parser.skip()
        parser.finish()
        return name, value
    parser.finish()
    return name, None


class _PredicateParser:
    def __init__(self, source: str, context: CargoTargetCfg | None) -> None:
        self.source = source
        self.context = context
        self.index = 0

    def skip(self) -> None:
        while self.index < len(self.source) and self.source[self.index] == " ":
            self.index += 1

    def take(self, token: str) -> bool:
        if self.source.startswith(token, self.index):
            self.index += len(token)
            return True
        return False

    def identifier(self) -> str:
        self.skip()
        start = self.index
        while self.index < len(self.source) and (
            self.source[self.index].isalnum() or self.source[self.index] == "_"
        ):
            self.index += 1
        value = self.source[start:self.index]
        if _IDENTIFIER.fullmatch(value) is None:
            raise ValueError("invalid cfg identifier")
        return value

    def string(self) -> str:
        self.skip()
        if self.index >= len(self.source) or self.source[self.index] != '"':
            raise ValueError("cfg value must be a quoted string")
        end = self.source.find('"', self.index + 1)
        if end == -1:
            raise ValueError("unterminated cfg string")
        value = self.source[self.index + 1:end]
        if any(char in value for char in ("\\", "\n", "\r", "\t")):
            raise ValueError("unsupported cfg string")
        self.index = end + 1
        return value

    def parse(self, depth: int) -> bool:
        if depth > 64:
            raise ValueError("Cargo target predicate is too deeply nested")
        self.skip()
        name = self.identifier()
        self.skip()
        if self.take("="):
            if self.context is None:
                raise ValueError("cfg context is required")
            value = self.string()
            return self.context._atom(name, value)
        if self.take("("):
            if name == "not":
                value = self.parse(depth + 1)
                self.skip()
                if not self.take(")"):
                    raise ValueError("not requires exactly one argument")
                return not value
            if name in {"all", "any"}:
                args = self.arguments(depth + 1)
                return all(args) if name == "all" else any(args)
            raise ValueError("unsupported cfg operator")
        if name in ("true", "false"):
            return name == "true"
        if self.context is None:
            raise ValueError("cfg context is required")
        return self.context._atom(name, None)

    def arguments(self, depth: int) -> list[bool]:
        args: list[bool] = []
        while True:
            self.skip()
            if self.take(")"):
                return args
            args.append(self.parse(depth))
            self.skip()
            if self.take(")"):
                return args
            if not self.take(","):
                raise ValueError("cfg arguments must be comma separated")

    def finish(self) -> None:
        self.skip()
        if self.index != len(self.source):
            raise ValueError("trailing cfg predicate syntax")
