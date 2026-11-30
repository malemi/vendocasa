#!/usr/bin/env python3
"""Access and client-identity checks of a VendoCasa deployment.

    deploy/check_deployment.py --project vendocasa-rehearsal --base-url http://127.0.0.1:8098 \
        --account-domain vendocasa.test --mailpit http://127.0.0.1:8096
    deploy/check_deployment.py --project vendocasa-live --base-url https://<hostname> \
        --account-domain <a domain the operator controls>

Requests go to --base-url, the first proxy: the rehearsal's stand-in, or the
host Caddy through the public hostname. Each request is bound to a chosen
local source address (127.0.0.2 and up): over loopback the server reaches its
own public address from them, so the first proxy sees distinct clients.

Checks, all under the production request limits:
0. the site's page is served, isolated from a page that opened it;
1. every registered /api route except the public ones refuses without a
   session and with an unknown one;
2. a listed disposable domain is refused, and leaves no link and no account;
3. a session opened on the server works, and stops working after sign-out;
4. client identity on uploads: two accounts send three uploads each from
   127.0.0.2, every request with a different forged X-Forwarded-For. The sixth
   is refused; an upload from 127.0.0.3 by a third account is accepted;
5. client identity on verification: 31 invalid link tokens from 127.0.0.2,
   each with a forged header; the last is refused with 429, and one from
   127.0.0.3 is not;
6. client identity on link requests, without sending mail: six requests for a
   listed disposable domain from 127.0.0.4, each with a forged header, are five
   403 and then 429, and one from 127.0.0.5 is 403. The limit comes first;
7. with --mailpit (rehearsal only, because it sends mail): one email a minute
   and five an hour per address, and twenty emails an hour in total, counted in
   the mail catcher, with the total holding across a backend restart.

Checks 2, 6 and 7 use loopback sources of their own, so that none uses up
another's limit.

The checks use up the limits of their loopback addresses, some for an hour: run
them on a backend that has just started, or restart it first.

Accounts are made and deleted through backend/scripts/accounts.py in a one-off
backend container; session tokens are never printed. Exit status 1 when any
check fails. Python standard library only.
"""

from __future__ import annotations

import argparse
import http.client
import json
import secrets
import ssl
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
TINY_PDF = b"%PDF-1.4\n1 0 obj << /Type /Catalog >> endobj\ntrailer << /Root 1 0 R >>\n%%EOF\n"
PUBLIC = {("GET", "/api/health"), ("POST", "/api/auth/link"), ("POST", "/api/auth/verify")}

failures: list[str] = []


def report(ok: bool, name: str, detail: str = "") -> None:
    print(f"{'PASS' if ok else 'FAIL'} {name}{': ' + detail if detail else ''}", flush=True)
    if not ok:
        failures.append(name)


class Target:
    def __init__(self, base_url: str) -> None:
        parsed = urllib.parse.urlsplit(base_url)
        self.scheme = parsed.scheme
        self.host = parsed.hostname or ""
        self.port = parsed.port or (443 if parsed.scheme == "https" else 80)

    def request(self, method: str, path: str, *, source: str = "127.0.0.2", headers: dict | None = None,
                body: bytes | None = None) -> tuple[int, dict, bytes]:
        if self.scheme == "https":
            conn: http.client.HTTPConnection = http.client.HTTPSConnection(
                self.host, self.port, timeout=30, source_address=(source, 0), context=ssl.create_default_context())
        else:
            conn = http.client.HTTPConnection(self.host, self.port, timeout=30, source_address=(source, 0))
        try:
            conn.request(method, path, body=body, headers=headers or {})
            response = conn.getresponse()
            return response.status, {k.lower(): v for k, v in response.getheaders()}, response.read()
        finally:
            conn.close()

    def json(self, method: str, path: str, payload: dict, **kwargs) -> tuple[int, bytes]:
        status, _, data = self.request(method, path, body=json.dumps(payload).encode(),
                                       headers={"content-type": "application/json", **kwargs.pop("headers", {})},
                                       **kwargs)
        return status, data


class Operator:
    """backend/scripts/accounts.py and SQL, in the project's containers."""

    def __init__(self, project: str) -> None:
        self.project = project

    def _run(self, args: list[str], what: str) -> str:
        result = subprocess.run([str(HERE / "compose.sh"), self.project, *args],
                                capture_output=True, text=True, check=False)
        if result.returncode != 0:
            raise RuntimeError(f"{what} failed: {result.stderr.strip()[-400:]}")
        return result.stdout.strip()

    def accounts(self, *args: str) -> str:
        output = self._run(["run", "--rm", "--no-deps", "-T", "backend", "python", "-m", "scripts.accounts", *args],
                           f"accounts {args[0]}")
        return output.splitlines()[-1] if output else ""

    def sql(self, statement: str) -> str:
        return self._run(["exec", "-T", "db", "psql", "-U", "postgres", "-d", "vendocasa", "-AtX", "-c", statement],
                         "sql")

    def restart_backend(self) -> None:
        # The same container, so that the log of what came before stays searchable.
        self._run(["restart", "backend"], "backend restart")
        self._run(["up", "-d", "--no-deps", "--no-recreate", "--wait", "backend"], "backend start")

    def routes(self) -> list[tuple[str, str]]:
        # The generated OpenAPI schema lists every route however routers are
        # nested, as backend/tests/test_access.py reads it; app.routes holds
        # included routers, not their routes.
        code = ("from app.main import app\n"
                "for path, operations in app.openapi()['paths'].items():\n"
                "    for method in sorted(operations):\n"
                "        print(method.upper(), path)\n")
        output = self._run(["run", "--rm", "--no-deps", "-T", "backend", "python", "-c", code], "route listing")
        pairs = []
        for line in output.splitlines():
            method, _, path = line.partition(" ")
            if method in {"GET", "POST", "PUT", "PATCH", "DELETE"} and path.startswith("/api"):
                pairs.append((method, path))
        return pairs


def concrete(path: str) -> str:
    out = []
    for part in path.split("/"):
        out.append("1" if part.startswith("{") and part.endswith("}") else part)
    return "/".join(out)


def multipart_pdf() -> tuple[bytes, str]:
    boundary = "vendocasa" + secrets.token_hex(8)
    body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"check.pdf\"\r\n"
            f"Content-Type: application/pdf\r\n\r\n").encode() + TINY_PDF + f"\r\n--{boundary}--\r\n".encode()
    return body, f"multipart/form-data; boundary={boundary}"


def check_anonymous(target: Target, operator: Operator) -> None:
    routes = operator.routes()
    report(PUBLIC <= set(routes) and len(routes) > 12, "route list", f"{len(routes)} method-and-path pairs")
    status, _, _ = target.request("GET", "/api/health")
    report(status == 200, "health is public", str(status))
    protected = [pair for pair in routes if pair not in PUBLIC]
    for name, credential in (("without a session", {}), ("with an unknown session",
                                                         {"authorization": f"Bearer {secrets.token_urlsafe(32)}"})):
        wrong = []
        for method, path in protected:
            body = b"{}" if method in {"POST", "PUT", "PATCH"} else None
            headers = {**credential, **({"content-type": "application/json"} if body else {})}
            status, answered, _ = target.request(method, concrete(path), body=body, headers=headers)
            if status != 401 or "bearer" not in answered.get("www-authenticate", "").lower():
                wrong.append(f"{method} {path} -> {status}")
        report(not wrong, f"every protected route refuses {name}",
               "; ".join(wrong) or f"{len(protected)} routes answered 401")


def listed_domain() -> str:
    domains = [line.strip() for line in (HERE.parent / "backend/data/disposable_domains.txt").read_text().splitlines()
               if line.strip() and not line.startswith("#")]
    return domains[len(domains) // 2]


def check_page(target: Target) -> None:
    status, headers, body = target.request("GET", "/")
    report(status == 200 and b'<div id="root">' in body, "the site's page is served", str(status))
    report(headers.get("cross-origin-opener-policy") == "same-origin", "the page is isolated from its opener",
           str(headers.get("cross-origin-opener-policy")))


def check_disposable(target: Target, operator: Operator) -> None:
    domain = listed_domain()
    email = f"check-{secrets.token_hex(4)}@{domain}"
    status, data = target.json("POST", "/api/auth/link", {"email": email}, source="127.0.0.6")
    rows = operator.sql(f"SELECT (SELECT count(*) FROM app.sign_in_link WHERE email = '{email}') || ' ' || "
                        f"(SELECT count(*) FROM app.account WHERE email = '{email}')")
    report(status == 403 and b"disposable_email" in data and rows == "0 0", f"disposable domain refused ({domain})",
           f"HTTP {status}; links and accounts: {rows}")


def check_session(target: Target, operator: Operator, domain: str) -> None:
    email = f"session-{secrets.token_hex(3)}@{domain}"
    try:
        headers = {"authorization": f"Bearer {operator.accounts('session', '--email', email)}"}
        before, _, _ = target.request("GET", "/api/semesters", headers=headers)
        out, _, _ = target.request("POST", "/api/auth/sign-out", headers=headers)
        after, _, _ = target.request("GET", "/api/semesters", headers=headers)
        report((before, out, after) == (200, 204, 401), "a session works until it is signed out",
               f"before {before}, sign-out {out}, after {after}")
    finally:
        operator.accounts("delete", "--email", email)


def check_upload_identity(target: Target, operator: Operator, domain: str) -> None:
    tag = secrets.token_hex(3)
    emails = [f"identity-{tag}-{name}@{domain}" for name in ("a", "b", "c")]
    try:
        tokens = [operator.accounts("session", "--email", email) for email in emails]
        statuses = []
        for i in range(6):
            body, content_type = multipart_pdf()
            status, _, _ = target.request("POST", "/api/documents/upload", source="127.0.0.2", body=body, headers={
                "authorization": f"Bearer {tokens[i % 2]}", "content-type": content_type,
                "x-forwarded-for": f"203.0.113.{10 + i}"})
            statuses.append(status)
        body, content_type = multipart_pdf()
        other, _, _ = target.request("POST", "/api/documents/upload", source="127.0.0.3", body=body, headers={
            "authorization": f"Bearer {tokens[2]}", "content-type": content_type})
        ok = statuses[:5] == [200] * 5 and statuses[5] == 429 and other == 200
        report(ok, "uploads are limited by the real client address",
               f"127.0.0.2 with forged headers: {statuses}; 127.0.0.3: {other}")
    finally:
        for email in emails:
            try:
                operator.accounts("delete", "--email", email)
            except RuntimeError as exc:
                report(False, f"delete {email}", str(exc))


def check_verify_identity(target: Target) -> None:
    statuses = []
    for i in range(31):
        status, _ = target.json("POST", "/api/auth/verify", {"token": secrets.token_urlsafe(32)},
                                source="127.0.0.2", headers={"x-forwarded-for": f"198.51.100.{10 + i}"})
        statuses.append(status)
    other, _ = target.json("POST", "/api/auth/verify", {"token": secrets.token_urlsafe(32)}, source="127.0.0.3")
    ok = statuses == [400] * 30 + [429] and other == 400
    report(ok, "verifications are limited by the real client address",
           f"127.0.0.2 with forged headers: {statuses.count(400)}x400 then {statuses[30:]}; 127.0.0.3: {other}")


def check_link_identity(target: Target) -> None:
    domain = listed_domain()

    def ask(i: int, source: str, forged: str) -> int:
        status, _ = target.json("POST", "/api/auth/link", {"email": f"limit{i}@{domain}"}, source=source,
                                headers={"x-forwarded-for": forged})
        return status

    statuses = [ask(i, "127.0.0.4", f"192.0.2.{10 + i}") for i in range(6)]
    other = ask(6, "127.0.0.5", "192.0.2.10")
    report(statuses == [403] * 5 + [429] and other == 403, "link requests are limited by the real client address",
           f"127.0.0.4 with forged headers: {statuses}; 127.0.0.5: {other}")


class Mailpit:
    def __init__(self, url: str) -> None:
        self.url = url.rstrip("/")

    def count(self, query: str) -> int:
        with urllib.request.urlopen(f"{self.url}/api/v1/search?query={urllib.parse.quote(query)}", timeout=10) as r:
            return int(json.load(r)["messages_count"])


def check_email_limits(target: Target, operator: Operator, mailpit: Mailpit, domain: str) -> None:
    tag = f"limits{secrets.token_hex(3)}"
    operator.sql("DELETE FROM app.sign_in_link")  # the rehearsal's own earlier requests
    sources = iter(range(20, 250))

    def ask(name: str) -> int:
        # A client address of its own for every request: these limits are not per client.
        status, _ = target.json("POST", "/api/auth/link", {"email": f"{tag}-{name}@{domain}"},
                                source=f"127.0.1.{next(sources)}")
        return status

    minute = [ask("minute"), ask("minute")]
    report(minute == [202, 429], "one email a minute per address, from any client", str(minute))

    hour = []
    for _ in range(6):
        operator.sql("UPDATE app.sign_in_link SET created_at = created_at - interval '61 seconds' "
                     f"WHERE email = '{tag}-hour@{domain}'")
        hour.append(ask("hour"))
    report(hour == [202] * 5 + [429], "five emails an hour per address, from any client", str(hour))

    # 1 + 5 emails so far; fourteen more reach the total of twenty.
    total = [ask(f"total{i}") for i in range(15)]
    report(total == [202] * 14 + [429], "twenty emails an hour in total", str(total))
    operator.restart_backend()
    after = ask("restart")
    report(after == 429, "the total holds across a backend restart", str(after))
    time.sleep(2)
    delivered = mailpit.count(tag)
    report(delivered == 20, "the mail catcher holds exactly the accepted emails", str(delivered))
    operator.sql(f"DELETE FROM app.sign_in_link WHERE email LIKE '{tag}-%'")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check a VendoCasa deployment.")
    parser.add_argument("--project", required=True, choices=["vendocasa-live", "vendocasa-rehearsal"])
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--account-domain", required=True,
                        help="the domain of the test accounts; in production, one the operator controls")
    parser.add_argument("--mailpit", help="rehearsal only: the mail catcher, for the email limits")
    args = parser.parse_args(argv)
    if args.mailpit and args.project != "vendocasa-rehearsal":
        parser.error("--mailpit sends emails; it runs only in the rehearsal")

    target = Target(args.base_url)
    operator = Operator(args.project)
    started = time.time()
    check_page(target)
    check_anonymous(target, operator)
    check_disposable(target, operator)
    check_session(target, operator, args.account_domain)
    check_upload_identity(target, operator, args.account_domain)
    check_verify_identity(target)
    check_link_identity(target)
    if args.mailpit:
        check_email_limits(target, operator, Mailpit(args.mailpit), args.account_domain)
    print(f"{len(failures)} failed, in {time.time() - started:.0f} s", flush=True)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
