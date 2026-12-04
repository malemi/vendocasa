#!/usr/bin/env python3
"""Search a running VendoCasa project for values that must not be there.

    deploy/search_absent.py <vendocasa-live|vendocasa-rehearsal> [<evidence path> ...]

- Container logs (the rehearsal's mail catcher excepted): sign-in link and
  session tokens, email addresses and tax codes.
- The latest daily and on-change dumps, decompressed, because a search of a
  compressed dump finds nothing even when a value is there: tokens and tax
  codes. The daily dump must also list no data of app.session and
  app.sign_in_link.
- Every row of every table in schemas app and omi: tax codes (the Agenzia names
  its archives after the person who downloads them).
- The evidence paths: tokens and tax codes.

A token is 43 base64url characters standing alone, with both letter cases, or any 43 in a row whose hash
the database holds. Text is searched as it is and decoded: percent-encoding,
quoted-printable and its line breaks, and the escapes of a quoted Python string,
so that an email in a log is read as the recipient would. Tax codes are searched
in either letter case, also with letters in place of digits (omocodia).

Each search first finds values planted for it: lines in the backend's log, plain
and encoded, and a row, deleted again, in omi.transactions, which has no zone and
so never reaches a valuation. A search that misses its planted value fails.
Prints names and counts, never a value. Exit status 1 when anything is found or a
search cannot find its planted value; 2 when an evidence path does not exist.
Python standard library only.
"""

from __future__ import annotations

import hashlib
import os
import quopri
import re
import secrets
import subprocess
import sys
import tempfile
import urllib.parse
from pathlib import Path

HERE = Path(__file__).resolve().parent
# Compose names its one-off containers vendocasa-..., and some names have 43 characters.
# A random token mixes the letter cases; the 43-character hyphenated words of the OMI zone
# descriptions are capitals only. The search by hash below still finds any real token.
TOKEN = re.compile(rb"(?<![A-Za-z0-9_-])(?!vendocasa-)(?=[A-Za-z0-9_-]{0,42}[a-z])(?=[A-Za-z0-9_-]{0,42}[A-Z])"
                   rb"[A-Za-z0-9_-]{43}(?![A-Za-z0-9_-])")
RUN = re.compile(rb"[A-Za-z0-9_-]{43,}")
HEX = re.compile(rb"[0-9A-Fa-f]+")  # geometries and digests; a token is never all hexadecimal
PLANTED_LINE = re.compile(rb"(?m)^planted-[0-9a-f]{8} .*$")
ADDRESS = re.compile(rb"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")
# Letters, then digits or the letters that replace them, with the month's letter in its place.
TAX_CODE_FORM = ("[A-Z]{6}[0-9LMNP-V]{2}[A-EHLMPRST][0-9LMNP-V]{2}[A-Z][0-9LMNP-V]{3}[A-Z]")
TAX_CODE = re.compile(f"(?i)(?<![A-Z0-9]){TAX_CODE_FORM}(?![A-Z0-9])".encode())
TAX_CODE_SQL = f"(?i)(?<![A-Z0-9]){TAX_CODE_FORM}(?![A-Z0-9])"
PLANTED_NAME = "QIP1_AAAAAA00A00A000A.zip"  # as the Agenzia names an archive
PATTERNS = {"token": TOKEN, "address": ADDRESS, "tax code": TAX_CODE}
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
        # An image built by Compose carries its labels, so any container of that image has the
        # project's; only Compose's own service containers have this last one.
        listing = subprocess.run(
            ["docker", "ps", "-a", "--filter", f"label=com.docker.compose.project={self.name}",
             "--filter", "label=com.docker.compose.oneoff=False",
             "--format", '{{.ID}} {{.Label "com.docker.compose.service"}}'],
            capture_output=True, text=True, check=True).stdout
        pairs = [line.split() for line in listing.splitlines() if line]
        services = {service: cid for cid, service in pairs}
        if len(services) != len(pairs):
            raise RuntimeError(f"more than one container of a service in project {self.name}")
        return services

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


def readings(data: bytes) -> list[bytes]:
    """The data as it is, and as an email client or a browser would read it."""
    plain = data.replace(b"\\r\\n", b"\n").replace(b"\\n", b"\n")  # escapes of a quoted Python string
    return [data, urllib.parse.unquote_to_bytes(data), quopri.decodestring(plain)]


def found(data: bytes, *names: str) -> int:
    """Matches of the named patterns, in whichever reading shows most."""
    return sum(max(len(PATTERNS[name].findall(reading)) for reading in readings(data)) for name in names)


def known_tokens(data: bytes, hashes: set[bytes]) -> int:
    """Any 43 characters in a row whose hash the database holds, whatever surrounds them."""
    count = 0
    for reading in readings(data) if hashes else []:
        for run in RUN.findall(reading):
            if not HEX.fullmatch(run):
                count += sum(hashlib.sha256(run[i:i + 43]).digest() in hashes for i in range(len(run) - 42))
    return count


def token_hashes(project: Project) -> set[bytes]:
    rows = project.sql("SELECT encode(token_hash, 'hex') FROM app.session "
                       "UNION ALL SELECT encode(token_hash, 'hex') FROM app.sign_in_link").decode().split()
    return {bytes.fromhex(row) for row in rows}


def stored(project: Project) -> int:
    return sum(int(project.sql(f"SELECT count(*) FROM {table} t WHERE t::text ~ '{TAX_CODE_SQL}'"))
               for table in project.sql(ROWS_SQL).decode().split())


def main(argv: list[str]) -> int:
    if not argv or argv[0] not in ("vendocasa-live", "vendocasa-rehearsal"):
        print("usage: deploy/search_absent.py <vendocasa-live|vendocasa-rehearsal> [<evidence path> ...]",
              file=sys.stderr)
        return 2
    for root in map(Path, argv[1:]):
        if not root.exists():
            print(f"search_absent.py: {root} does not exist", file=sys.stderr)
            return 2
    project = Project(argv[0])
    token = secrets.token_urlsafe(32)
    mark = f"planted-{secrets.token_hex(4)}"
    containers = {service: cid for service, cid in project.containers().items() if service != "mailpit"}

    # Logs: planted lines, which a later run leaves out, and then what the rest holds. The
    # encoded one is how smtplib prints the sign-in message: a quoted Python string in
    # quoted-printable, with a soft line break inside the token.
    plain = f"{mark} {token} planted@example.test {PLANTED_NAME}"
    encoded = (f"{mark} send: b'=23accesso=3D{token[:20]}=\\r\\n{token[20:]}\\r\\n' "
               f"to=planted%40example.test {PLANTED_NAME.lower()}")
    for line in (plain, encoded):
        subprocess.run(["docker", "exec", "-i", containers["backend"], "sh", "-c", "cat > /proc/1/fd/1"],
                       input=line.encode() + b"\n", check=True)
    planted_lines = [line for line in project.logs(containers["backend"]).splitlines()
                     if line.startswith(mark.encode())]
    report(len(planted_lines) == 2 and all(found(line, name) == 1 for line in planted_lines for name in PATTERNS),
           "the log search finds its planted token, address and tax code, plain and encoded",
           f"{len(planted_lines)} lines")
    planted_hash = {hashlib.sha256(token.encode()).digest()}
    report(all(known_tokens(line, planted_hash) for line in planted_lines)
           and known_tokens(b"x" + token.encode() + b"y", planted_hash) > 0,
           "the search by hash finds a token inside other text", f"{len(planted_lines)} lines")
    hashes = token_hashes(project)
    logs = {service: PLANTED_LINE.sub(b"", project.logs(cid)) for service, cid in containers.items()}
    held = {service: found(data, *PATTERNS) + known_tokens(data, hashes) for service, data in logs.items()}
    report(not any(held.values()), "no token, address or tax code in the container logs",
           ", ".join(f"{service} {count}" for service, count in sorted(held.items())))

    with tempfile.TemporaryDirectory() as tmp:
        directory = Path(tmp)
        try:
            project.sql("INSERT INTO omi.transactions (municipality, notes) "
                        f"VALUES ('{mark}', '{token} {PLANTED_NAME}')")
            planted = project.backup("daily", directory)
            report(all(found(project.decompressed(planted), name) == 1 for name in ("token", "tax code")),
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
        report(found(data, "token", "tax code") + known_tokens(data, hashes) == 0,
               f"no token and no tax code in {dumps[-1].name}", f"{len(data)} bytes searched")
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
            for name, matches in (("token", found(data, "token") + known_tokens(data, hashes)),
                                  ("tax code", found(data, "tax code"))):
                if matches:
                    hits += matches
                    print(f"  {name} x{matches} in {path}")
    if argv[1:]:
        report(hits == 0 and files > 0, "no token and no tax code in the evidence", f"{files} files")
    print(f"{len(failures)} failed", flush=True)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
