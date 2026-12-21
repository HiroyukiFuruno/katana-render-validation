from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
from typing import Any
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from publication_contract import PublicationError, VERSION


def _registry_version(package: str, version: str) -> dict[str, Any] | None:
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{3,63}", package) or not VERSION.fullmatch(version):
        raise PublicationError("invalid crate identity for registry verification")
    request = Request(f"https://index.crates.io/{package[:2]}/{package[2:4]}/{package}", headers={
        "User-Agent": "KatanA owner publication verification",
        "Cache-Control": "no-cache",
    })
    try:
        with urlopen(request, timeout=15) as response:
            rows = [json.loads(line) for line in response if line.strip()]
    except HTTPError as error:
        if error.code == 404:
            return None
        raise PublicationError(f"public sparse index could not be verified for {package}") from error
    except (OSError, json.JSONDecodeError) as error:
        raise PublicationError(f"public sparse index could not be verified for {package}") from error
    if not rows or not all(isinstance(row, dict) for row in rows):
        raise PublicationError(f"public sparse index is malformed for {package}")
    for row in rows:
        if (row.get("name") != package
                or not isinstance(row.get("vers"), str) or not row["vers"]
                or not isinstance(row.get("yanked"), bool)
                or not isinstance(row.get("cksum"), str)
                or not re.fullmatch(r"[0-9a-f]{64}", row["cksum"])):
            raise PublicationError(f"public sparse index is malformed for {package}")
    matches = [row for row in rows if row["vers"] == version]
    if len(matches) > 1:
        raise PublicationError(f"public sparse index is ambiguous for {package} {version}")
    return matches[0] if matches else None


def _published(package: str, version: str) -> bool:
    entry = _registry_version(package, version)
    if entry is None:
        return False
    if entry["yanked"]:
        raise PublicationError(f"published crate version is yanked: {package} {version}")
    return True


def _package_archive_checksum(target: Path, name: str, version: str) -> str:
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{3,63}", name) or not VERSION.fullmatch(version):
        raise PublicationError("invalid crate identity for registry verification")
    archive = target / "package" / f"{name}-{version}.crate"
    with archive.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _verify_registry_checksum(name: str, version: str, digest: str, *, download: bool = False) -> None:
    entry = _registry_version(name, version)
    if entry is None or entry["yanked"] or entry["cksum"] != digest:
        raise PublicationError(f"published bytes differ from the verified package: {name} {version}")
    if download:
        url = f"https://static.crates.io/crates/{name}/{name}-{version}.crate"
        try:
            with urlopen(Request(url, headers={"Cache-Control": "no-cache"}), timeout=30) as archive:
                received = hashlib.file_digest(archive, "sha256").hexdigest()
        except OSError as error:
            raise PublicationError(f"public crate download could not be verified for {name}") from error
        if received != digest:
            raise PublicationError(f"downloaded bytes differ from the verified package: {name} {version}")


def verify_registry_archive(target: Path, name: str, version: str, *, download: bool = False) -> str:
    digest = _package_archive_checksum(target, name, version)
    _verify_registry_checksum(name, version, digest, download=download)
    return digest
