#!/usr/bin/env python3
"""Search a running VendoCasa project for values that must not be there.

    deploy/search_absent.py <vendocasa|vendocasa-rehearsal> [<evidence path> ...]

- Container logs (the rehearsal's mail catcher excepted): sign-in link and
  session tokens, email addresses and tax codes.
- The latest daily and on-change dumps, decompressed, because a search of a
  compressed dump finds nothing even when a value is there: tokens and tax
  codes. The daily dump must also list no data of app.session and
  app.sign_in_link.
- Every row of every table in schemas app and omi: tax codes (the Agenzia names
  its archives after the person who downloads them).
- The evidence paths: tokens and tax codes.

A token is 43 base64url characters standing alone. Each search first finds a
value planted for it: a line in the backend's log, and a row, deleted again, in
omi.transactions, which has no zone and so never reaches a valuation. A search
that misses its planted value fails. Prints names and counts, never a value.
Exit status 1 when anything is found or a search cannot find its planted value.
Python standard library only.
"""

from __future__ import annotations

import os
import re
import secrets
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
# Compose names its one-off containers vendocasa-..., and some names have 43 characters.
TOKEN = re.compile(rb"(?<![A-Za-z0-9_-])(?!vendocasa-)[A-Za-z0-9_-]{43}(?![A-Za-z0-9_-])")
PLANTED_LINE = re.compile(rb"(?m)^planted-[0-9a-f]{8} .*$")
ADDRESS = re.compile(rb"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")
TAX_CODE = re.compile(rb"(?<![A-Z0-9])[A-Z]{6}[0-9]{2}[A-Z][0-9]{2}[A-Z][0-9]{3}[A-Z](?![A-Z0-9])")
TAX_CODE_SQL = "(?<![A-Z0-9])[A-Z]{6}[0-9]{2}[A-Z][0-9]{2}[A-Z][0-9]{3}[A-Z](?![A-Z0-9])"
PLANTED_NAME = "QIP1_AAAAAA00A00A000A.zip"  # as the Agenzia names an archive
ROWS_SQL = (
    "SELECT n.nspname || '.' || c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
    "WHERE n.nspname IN ('app', 'omi') AND c.relkind = 'r' ORDER BY 1"
)

failures: list[str] = []


def report(ok: bool, name: str, detail: str) -> None:
    print(f"{'PASS' if ok else 'FAIL'} {name}: {detail}", flush=True)
    if not ok:
        failures.append(name)


class Project:
    def __init__(self, name: str) -> None:
        self.name = name

    def compose(self, *args: str, stdin=None) -> bytes:
        result = subprocess.run([str(HERE / "compose.sh"), self.name, *args], stdin=stdin,
                                capture_output=True, check=False)
        if result.returncode != 0:
            raise RuntimeError(f"compose {args[0]} {args[-1][:40]}: {result.stderr.decode(errors='replace')[-300:]}")
        return result.stdout

    def sql(self, statement: str) -> bytes:
        return self.compose("exec", "-T", "db", "psql", "-U", "postgres", "-d", "vendocasa", "-AtXq",
                            "-v", "ON_ERROR_STOP=1", "-c", statement)

    def containers(self) -> dict[str, str]:
        listing = subprocess.run(
            ["docker", "ps", "-a", "--filter", f"label=com.docker.compose.project={self.name}",
             "--format", '{{.ID}} {{.Label "com.docker.compose.service"}}'],
            capture_output=True, text=True, check=True).stdout
        return {line.split()[1]: line.split()[0] for line in listing.splitlines() if line}

    def logs(self, container: str) -> bytes:
        result = subprocess.run(["docker", "logs", container], capture_output=True, check=True)
        return result.stdout + result.stderr

    def decompressed(self, dump: Path) -> bytes:
        with dump.open("rb") as handle:
            return self.compose("exec", "-T", "db", "pg_restore", "-f", "-", stdin=handle)

    def listing(self, dump: Path) -> bytes:
        with dump.open("rb") as handle:
            return self.compose("exec", "-T", "db", "pg_restore", "-l", stdin=handle)

    def backup(self, mode: str, directory: Path) -> Path:
        result = subprocess.run([str(HERE / "backup.sh"), self.name, mode], capture_output=True, text=True,
                                env={**os.environ, "BACKUP_DIR": str(directory)}, check=False)
        if result.returncode != 0:
            raise RuntimeError(f"backup {mode}: {result.stderr[-300:]}")
        return max((directory / self.name).glob(f"{mode}-*.dump"))


def found(data: bytes, *patterns: re.Pattern[bytes]) -> int:
    return sum(len(pattern.findall(data)) for pattern in patterns)


def stored(project: Project) -> int:
    return sum(int(project.sql(f"SELECT count(*) FROM {table} t WHERE t::text ~ '{TAX_CODE_SQL}'"))
               for table in project.sql(ROWS_SQL).decode().split())


def main(argv: list[str]) -> int:
    if not argv or argv[0] not in ("vendocasa", "vendocasa-rehearsal"):
        print("usage: deploy/search_absent.py <vendocasa|vendocasa-rehearsal> [<evidence path> ...]", file=sys.stderr)
        return 2
    project = Project(argv[0])
    token = secrets.token_urlsafe(32)
    mark = f"planted-{secrets.token_hex(4)}"
    containers = {service: cid for service, cid in project.containers().items() if service != "mailpit"}

    # Logs: a planted line, which a later run leaves out, and then what the rest holds.
    subprocess.run(["docker", "exec", containers["backend"], "sh", "-c",
                    f"echo '{mark} {token} planted@example.test {PLANTED_NAME}' > /proc/1/fd/1"], check=True)
    planted_lines = [line for line in project.logs(containers["backend"]).splitlines()
                     if line.startswith(mark.encode())]
    report(len(planted_lines) == 1
           and all(found(planted_lines[0], pattern) == 1 for pattern in (TOKEN, ADDRESS, TAX_CODE)),
           "the log search finds its planted token, address and tax code", f"{len(planted_lines)} line")
    held = {service: found(PLANTED_LINE.sub(b"", project.logs(cid)), TOKEN, ADDRESS, TAX_CODE)
            for service, cid in containers.items()}
    report(not any(held.values()), "no token, address or tax code in the container logs",
           ", ".join(f"{service} {count}" for service, count in sorted(held.items())))

    with tempfile.TemporaryDirectory() as tmp:
        directory = Path(tmp)
        try:
            project.sql("INSERT INTO omi.transactions (municipality, notes) "
                        f"VALUES ('{mark}', '{token} {PLANTED_NAME}')")
            planted = project.backup("daily", directory)
            report(found(project.decompressed(planted), TOKEN) == 1
                   and found(project.decompressed(planted), TAX_CODE) == 1,
                   "the dump search finds its planted token and tax code", planted.name)
            report(stored(project) == 1, "the search of stored rows finds its planted tax code", "1 expected")
        finally:
            project.sql(f"DELETE FROM omi.transactions WHERE municipality = '{mark}'")

    backups = Path(os.environ.get("BACKUP_DIR", Path.home() / "backups" / "vendocasa")) / project.name
    for mode in ("daily", "on-change"):
        dumps = sorted(backups.glob(f"{mode}-*.dump"))
        if not dumps:
            report(False, f"a {mode} dump to search", f"none in {backups}")
            continue
        data = project.decompressed(dumps[-1])
        report(found(data, TOKEN, TAX_CODE) == 0, f"no token and no tax code in {dumps[-1].name}",
               f"{len(data)} bytes searched")
        listing = project.listing(dumps[-1]).decode()
        carried = [line for line in listing.splitlines()
                   if "TABLE DATA" in line and ("app session" in line or "app sign_in_link" in line)]
        report(not carried, f"{dumps[-1].name} lists no link and no session data", f"{len(carried)} entries")

    count = stored(project)
    report(count == 0, "no tax code in any stored row", str(count))

    files = hits = 0
    for root in map(Path, argv[1:]):
        for path in [root] if root.is_file() else sorted(p for p in root.rglob("*") if p.is_file()):
            files += 1
            data = path.read_bytes()
            for name, pattern in (("token", TOKEN), ("tax code", TAX_CODE)):
                matches = len(pattern.findall(data))
                if matches:
                    hits += matches
                    print(f"  {name} x{matches} in {path}")
    if argv[1:]:
        report(hits == 0, "no token and no tax code in the evidence", f"{files} files")
    print(f"{len(failures)} failed", flush=True)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
