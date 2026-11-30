#!/usr/bin/env python3
"""Search kept evidence for a VendoCasa project's secret values.

    deploy/scan_evidence.py <vendocasa|vendocasa-rehearsal> <path> [<path>...]

The values are the project's generated database passwords
(~/.config/vendocasa/<project>/generated.env) and, for production, the
operator's provider key and mail password (~/.config/vendocasa/secrets.env).
Every file under the given paths is read as bytes. The scan prints only file names and match counts, never a value,
and exits with 1 when it finds any. Python standard library only.
"""

from __future__ import annotations

import sys
from pathlib import Path

CONFIG = Path.home() / ".config" / "vendocasa"
MIN_LENGTH = 12  # shorter values are placeholders, not secrets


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


def secret_values(project: str) -> dict[str, bytes]:
    generated = read_env(CONFIG / project / "generated.env")
    found = {name: generated.get(name, "") for name in ("POSTGRES_PASSWORD", "APP_DB_PASSWORD")}
    missing = [name for name, value in found.items() if not value]
    if project == "vendocasa":
        operator = read_env(CONFIG / "secrets.env")
        for name in ("ANTHROPIC_API_KEY", "SMTP_PASSWORD"):
            found[name] = operator.get(name, "")
    if missing:
        raise SystemExit(f"scan_evidence.py: {', '.join(missing)} not found for {project}")
    return {name: value.encode() for name, value in found.items() if len(value) >= MIN_LENGTH}


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(__doc__.strip().splitlines()[2].strip(), file=sys.stderr)
        return 2
    values = secret_values(argv[0])
    files = 0
    hits = 0
    for root in map(Path, argv[1:]):
        for path in [root] if root.is_file() else sorted(p for p in root.rglob("*") if p.is_file()):
            files += 1
            data = path.read_bytes()
            for name, value in values.items():
                count = data.count(value)
                if count:
                    hits += count
                    print(f"FOUND {name} x{count} in {path}")
    print(f"scan_evidence.py: {len(values)} secret values searched in {files} files; {hits} matches")
    return 1 if hits else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
