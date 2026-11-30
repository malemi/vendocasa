#!/usr/bin/env python3
"""Ask the operator, on the server, for the values only the operator holds.

    python3 deploy/configure.py

Asks for the Anthropic API key, the mail account that sends the sign-in links
with its password (for Gmail, an app password), and the owner's address. The
key and the password are typed hidden and never appear on a command line or on
the screen, so it runs only in a terminal. Pressing Enter keeps the value
already configured, and Ctrl-C leaves everything as it was.

Before writing, it checks the mail login over TLS without sending anything, and
the API key against Anthropic's free model list. It then writes
~/.config/vendocasa/secrets.env, mode 0600, in one step. deploy/make_secrets.py
reads that file. Python standard library only.
"""

from __future__ import annotations

import getpass
import os
import re
import smtplib
import ssl
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

CONFIG = Path.home() / ".config" / "vendocasa"
SECRETS = CONFIG / "secrets.env"
MODELS_URL = "https://api.anthropic.com/v1/models?limit=1"
TIMEOUT_SECONDS = 20
# The backend checks addresses in full at startup (app/services/accounts.py).
ADDRESS = re.compile(r"[^@\s,;<>\"]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+")


class Refused(Exception):
    pass


def unquote(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
        return value[1:-1]
    return value


def read_env(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if path.exists():
        for line in path.read_text().splitlines():
            key, sep, value = line.partition("=")
            if sep and not key.strip().startswith("#"):
                values[key.strip()] = unquote(value)
    return values


def ask(label: str, current: str, *, hidden: bool = False, default: str = "") -> str:
    """The typed value, or the configured one, or the default."""
    if hidden:
        hint = " [keep the configured value]" if current else ""
        typed = getpass.getpass(f"{label} (hidden){hint}: ").strip()
    else:
        shown = current or default
        typed = input(f"{label}{f' [{shown}]' if shown else ''}: ").strip()
    value = typed or current or default
    if not value:
        raise Refused(f"{label} is required; nothing changed")
    if "'" in value or "\n" in value or value.endswith("\\"):
        raise Refused(f"{label} contains a single quote or a newline, or ends with a backslash; nothing changed")
    return value


def ask_address(label: str, current: str, *, default: str = "") -> str:
    value = ask(label, current, default=default)
    if not value.isascii() or not ADDRESS.fullmatch(value):
        raise Refused(f"{label}: not a usable email address; nothing changed")
    return value


def check_mail(host: str, port: int, security: str, user: str, password: str) -> None:
    context = ssl.create_default_context()
    try:
        if security == "tls":
            connection: smtplib.SMTP = smtplib.SMTP_SSL(host, port, timeout=TIMEOUT_SECONDS, context=context)
        else:
            connection = smtplib.SMTP(host, port, timeout=TIMEOUT_SECONDS)
        with connection as smtp:
            if security == "starttls":
                smtp.starttls(context=context)
            smtp.login(user, password)
    except UnicodeError:
        raise Refused("the mail account or its password has a character that a mail login cannot carry; "
                      "nothing changed") from None
    except (smtplib.SMTPException, OSError) as exc:
        raise Refused(f"the mail login failed ({type(exc).__name__}); nothing changed") from None


def check_key(key: str) -> None:
    request = urllib.request.Request(MODELS_URL, headers={"x-api-key": key, "anthropic-version": "2023-06-01"})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS):
            pass
    except (urllib.error.URLError, OSError, ValueError) as exc:
        detail = f"HTTP {exc.code}" if isinstance(exc, urllib.error.HTTPError) else type(exc).__name__
        raise Refused(f"the API key check failed ({detail}); nothing changed") from None


def write(values: dict[str, str]) -> None:
    CONFIG.mkdir(parents=True, exist_ok=True)
    os.chmod(CONFIG, 0o700)
    fd, temporary = tempfile.mkstemp(dir=CONFIG, prefix=".secrets.")  # created 0600
    try:
        with os.fdopen(fd, "w") as handle:
            handle.writelines(f"{key}='{value}'\n" for key, value in values.items())
        os.replace(temporary, SECRETS)
    except BaseException:
        os.unlink(temporary)
        raise


def main() -> int:
    if not sys.stdin.isatty():
        print("configure.py: run it in a terminal on the server, where the key and the password are typed hidden",
              file=sys.stderr)
        return 1
    current = read_env(SECRETS)
    try:
        key = ask("Anthropic API key", current.get("ANTHROPIC_API_KEY", ""), hidden=True)
        user = ask("Mail account that sends the sign-in links (a Gmail address)", current.get("SMTP_USER", ""))
        password = ask("Its password (for Gmail, an app password)", current.get("SMTP_PASSWORD", ""), hidden=True)
        if user.endswith("@gmail.com"):
            password = password.replace(" ", "")  # Gmail shows app passwords in groups
        host = ask("Mail server", current.get("SMTP_HOST", ""), default="smtp.gmail.com")
        port = ask("Port", current.get("SMTP_PORT", ""), default="587")
        security = ask("Security, starttls or tls", current.get("SMTP_SECURITY", ""), default="starttls")
        # Another account does not keep the sender of the previous one.
        kept = current.get("SMTP_SENDER", "") if user == current.get("SMTP_USER") else ""
        sender = ask_address("Sender address", kept, default=user)
        owner = ask_address("Owner's email address", current.get("OWNER_EMAIL", ""))
        if not port.isdigit() or security not in ("starttls", "tls"):
            raise Refused("the port must be a number and the security starttls or tls; nothing changed")
        check_mail(host, int(port), security, user, password)
        print("Mail login: accepted")
        check_key(key)
        print("API key: accepted")
        values = {
            **current,
            "ANTHROPIC_API_KEY": key, "SMTP_HOST": host, "SMTP_PORT": port, "SMTP_SECURITY": security,
            "SMTP_USER": user, "SMTP_PASSWORD": password, "SMTP_SENDER": sender, "OWNER_EMAIL": owner,
        }
        write(values)
    except Refused as refused:
        print(f"configure.py: {refused}", file=sys.stderr)
        return 1
    except (KeyboardInterrupt, EOFError):
        print("\nconfigure.py: interrupted; nothing changed", file=sys.stderr)
        return 1
    print(f"{SECRETS}: written, {', '.join(f'{k}({len(v)})' for k, v in values.items())}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
