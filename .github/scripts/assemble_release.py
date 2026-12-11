#!/usr/bin/env python3
"""Assemble and verify installers staged by the private build repository."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
STAGING = ROOT / "staging"
DIST = ROOT / "dist"
TAG_RE = re.compile(r"^v[A-Za-z0-9._+-]+$")
NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]*$")


def fail(message: str) -> None:
    print(f"error: {message}", file=sys.stderr)
    raise SystemExit(1)


def safe_name(value: str) -> str:
    if not NAME_RE.fullmatch(value):
        fail(f"asset name is not safe: {value!r}")
    if value == "SHA256SUMS.txt":
        fail("asset name is reserved: SHA256SUMS.txt")
    return value


def digest(path: Path) -> str:
    value = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            value.update(block)
    return value.hexdigest()


def main() -> int:
    manifest_path = STAGING / "manifest.json"
    if not manifest_path.is_file():
        fail("staging/manifest.json is missing")
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        fail(f"manifest is not valid JSON: {error}")

    tag = str(manifest.get("tag", ""))
    if not TAG_RE.fullmatch(tag):
        fail(f"invalid release tag: {tag!r}")
    notes = str(manifest.get("notes", "")).strip()
    if not notes:
        fail("release notes are empty")
    assets = manifest.get("assets")
    if not isinstance(assets, list) or not assets:
        fail("manifest has no assets")

    if DIST.exists():
        shutil.rmtree(DIST)
    DIST.mkdir()

    sums: list[str] = []
    names: set[str] = set()
    for asset in assets:
        if not isinstance(asset, dict):
            fail("manifest asset is not an object")
        name = safe_name(str(asset.get("name", "")))
        if name in names:
            fail(f"duplicate asset name: {name}")
        names.add(name)

        expected_hash = str(asset.get("sha256", ""))
        if not re.fullmatch(r"[0-9a-f]{64}", expected_hash):
            fail(f"invalid sha256 for {name}")
        try:
            expected_size = int(asset.get("size", -1))
        except (TypeError, ValueError):
            fail(f"invalid size for {name}")

        parts = asset.get("parts") or []
        if not isinstance(parts, list):
            fail(f"invalid parts for {name}")

        target = DIST / name
        if parts:
            with target.open("wb") as output:
                for part_name in parts:
                    part = STAGING / "assets" / safe_name(str(part_name))
                    if not part.is_file():
                        fail(f"missing part: {part}")
                    with part.open("rb") as source:
                        shutil.copyfileobj(source, output, 1024 * 1024)
        else:
            source = STAGING / "assets" / name
            if not source.is_file():
                fail(f"missing asset: {source}")
            shutil.copyfile(source, target)

        actual_size = target.stat().st_size
        if actual_size != expected_size:
            fail(f"size mismatch for {name}: {actual_size} != {expected_size}")
        actual_hash = digest(target)
        if actual_hash != expected_hash:
            fail(f"sha256 mismatch for {name}")
        sums.append(f"{actual_hash}  {name}")
        print(f"{name} {actual_size} bytes ok")

    (DIST / "SHA256SUMS.txt").write_text("\n".join(sums) + "\n", encoding="utf-8")
    (ROOT / "release-notes.md").write_text(notes + "\n", encoding="utf-8")
    print(f"ready: {len(sums)} installer(s) for {tag}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
