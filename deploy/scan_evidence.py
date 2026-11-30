#!/usr/bin/env python3
"""Search kept evidence for a VendoCasa project's secret values.

    deploy/scan_evidence.py <vendocasa-live|vendocasa-rehearsal> <path> [<path>...]

The values are the project's generated database passwords
(~/.config/vendocasa/<project>/generated.env) and, for production, the
operator's provider key and mail password (~/.config/vendocasa/secrets.env).
Every file under the given paths is read as bytes, and each value is looked for
as it is, percent-encoded, and base64-encoded, as a mail login would carry it.

Prints only file names and match counts, never a value. Exit status 1 when it
finds any; 2 when it could not search: a value it should know is missing or too
short to look for, a path does not exist, or no file was there to read. Python
standard library only.
"""

from __future__ import annotations

import base64
import sys
import urllib.parse
from pathlib import Path

CONFIG = Path.home() / ".config" / "vendocasa"
GENERATED = ("POSTGRES_PASSWORD", "APP_DB_PASSWORD")
OPERATOR = ("ANTHROPIC_API_KEY", "SMTP_PASSWORD")
MIN_LENGTH = 6  # a shorter value would be found by chance


def read_env(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if path.exists():
        for line in path.read_text().splitlines():
            key, sep, value = line.partition("=")
            if not sep:
                continue
            value = value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
                value = value[1:-1]
            values[key.strip()] = value
    return values


def secret_values(project: str) -> dict[str, str]:
    generated = read_env(CONFIG / project / "generated.env")
    found = {name: generated.get(name, "") for name in GENERATED}
    if project == "vendocasa-live":
        operator = read_env(CONFIG / "secrets.env")
        found |= {name: operator.get(name, "") for name in OPERATOR}
    for name, value in found.items():
        if not value:
            raise SystemExit(f"scan_evidence.py: {name} of {project} not found: nothing was searched")
        if len(value) < MIN_LENGTH:
            raise SystemExit(f"scan_evidence.py: {name} is too short to search for: nothing was searched")
    return found


def forms(value: str) -> set[bytes]:
    """The value as it is, percent-encoded, and inside any base64 text."""
    raw = value.encode()
    encoded = {raw, urllib.parse.quote(value, safe="").encode()}
    for offset in range(3):  # where the value starts within a group of three bytes
        text = base64.b64encode(b"\0" * offset + raw)
        # Leave out the characters that also depend on the bytes around the value.
        start = (offset * 8 + 5) // 6
        end = (offset + len(raw)) * 8 // 6
        encoded.add(text[start:end])
    return encoded


def main(argv: list[str]) -> int:
    if len(argv) < 2 or argv[0] not in ("vendocasa-live", "vendocasa-rehearsal"):
        print("usage: deploy/scan_evidence.py <vendocasa-live|vendocasa-rehearsal> <path> [<path>...]", file=sys.stderr)
        return 2
    try:
        values = {name: forms(value) for name, value in secret_values(argv[0]).items()}
    except SystemExit as refused:
        print(refused, file=sys.stderr)
        return 2
    files = hits = 0
    for root in map(Path, argv[1:]):
        if not root.exists():
            print(f"scan_evidence.py: {root} does not exist", file=sys.stderr)
            return 2
        for path in [root] if root.is_file() else sorted(p for p in root.rglob("*") if p.is_file()):
            files += 1
            data = path.read_bytes()
            for name, variants in values.items():
                count = sum(data.count(variant) for variant in variants)
                if count:
                    hits += count
                    print(f"FOUND {name} x{count} in {path}")
    print(f"scan_evidence.py: {len(values)} secret values searched in {files} files; {hits} matches")
    if not files:
        print("scan_evidence.py: no file to search", file=sys.stderr)
        return 2
    return 1 if hits else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
