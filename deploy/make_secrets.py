#!/usr/bin/env python3
"""Generate one VendoCasa project's secrets and environment files.

    deploy/make_secrets.py --rehearsal
    deploy/make_secrets.py --production --hostname vendocasa.example.org

Writes ~/.config/vendocasa/<project>/, mode 0700, with files of mode 0600:
- db.env, backend.env, import.env: each service's secrets;
- compose.env: the project's settings for deploy/compose.sh (no secret);
- host-site.caddy: deploy/host-site.caddy rendered for the project;
- generated.env: the generated passwords, created once and never rewritten.

Each file is written in one step, so an interrupted run leaves the old one. The
database keeps the passwords it was created with, so the tool refuses when
generated.env is incomplete, or is missing while the project's database volume
exists; it never makes new ones in their place.

The project is vendocasa-rehearsal (loopback rehearsal: mail goes to the mail
catcher, and the provider key is a placeholder that is never sent) or
vendocasa-live (production: the operator's values come from
~/.config/vendocasa/secrets.env, written by deploy/configure.py). The two never
share a generated value. The tool prints names and lengths, never values.
Python standard library only.
"""

from __future__ import annotations

import argparse
import os
import secrets
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
CONFIG = Path.home() / ".config" / "vendocasa"
DATA = Path.home() / "vendocasa-data"

PROJECTS = {
    "vendocasa-rehearsal": {
        "public_url": "http://127.0.0.1:8098",
        "site_address": "http://127.0.0.1:8098",
        "web_port": "8095",
        "mailpit_port": "8096",
        "edge_subnet": "172.31.95.0/24",
        "edge_gateway": "172.31.95.1",
    },
    "vendocasa-live": {
        "web_port": "8094",
        "edge_subnet": "172.31.94.0/24",
        "edge_gateway": "172.31.94.1",
    },
}
GENERATED_KEYS = ("POSTGRES_PASSWORD", "APP_DB_PASSWORD")
OPERATOR_KEYS = ("ANTHROPIC_API_KEY", "SMTP_HOST", "SMTP_PORT", "SMTP_SECURITY", "SMTP_USER", "SMTP_PASSWORD",
                 "SMTP_SENDER", "OWNER_EMAIL")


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


def write_private(path: Path, text: str) -> None:
    fd, temporary = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")  # created 0600
    try:
        with os.fdopen(fd, "w") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    except BaseException:
        os.unlink(temporary)
        raise


def write_env(path: Path, values: dict[str, str]) -> None:
    """Write KEY='value' lines. Compose takes single quotes literally, so a `$`
    or ` #` in an operator's password reaches the service unchanged. Only a
    final backslash would escape the closing quote."""
    for key, value in values.items():
        if "\n" in value or "'" in value or value.endswith("\\"):
            raise SystemExit(f"make_secrets.py: {key} contains a newline or a single quote, or ends with a backslash")
    write_private(path, "".join(f"{key}='{value}'\n" for key, value in values.items()))
    print(f"{path.name}: " + ", ".join(f"{key}({len(value)})" for key, value in values.items()))


def database_exists(project: str) -> bool:
    """Whether the project's database volume exists. Without an answer, assume it does."""
    listing = subprocess.run(["docker", "volume", "ls", "--quiet", "--filter", f"name=^{project}_vendocasa-db$"],
                             capture_output=True, text=True, check=False)
    return listing.returncode != 0 or bool(listing.stdout.strip())


def generated(project: str, directory: Path) -> dict[str, str]:
    path = directory / "generated.env"
    if path.exists():
        values = read_env(path)
        missing = [key for key in GENERATED_KEYS if not values.get(key)]
        if missing:
            raise SystemExit(f"make_secrets.py: {path} lacks {', '.join(missing)}. The database keeps the passwords it "
                             "was created with: restore the file, or remove it if the project has no database")
        print(f"{path.name}: kept, " + ", ".join(f"{key}({len(values[key])})" for key in GENERATED_KEYS))
        return values
    if database_exists(project):
        raise SystemExit(f"make_secrets.py: {path} is missing and the project's database volume exists. New passwords "
                         "would not open it: restore the file, or remove the volume if its data is not needed")
    values = {key: secrets.token_urlsafe(32) for key in GENERATED_KEYS}
    write_env(path, values)
    return values


def render_host_site(site_address: str, upstream: str) -> str:
    template = (HERE / "host-site.caddy").read_text()
    lines = [line for line in template.splitlines() if not line.startswith("#")]
    text = "\n".join(lines).strip() + "\n"
    if text.count("SITE_ADDRESS") != 1 or text.count("UPSTREAM") != 1:
        raise SystemExit("make_secrets.py: host-site.caddy must name SITE_ADDRESS and UPSTREAM once each")
    return text.replace("SITE_ADDRESS", site_address).replace("UPSTREAM", upstream)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate a VendoCasa project's secrets and environment files.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--rehearsal", action="store_true", help="the loopback rehearsal, vendocasa-rehearsal")
    mode.add_argument("--production", action="store_true", help="production, vendocasa-live")
    parser.add_argument("--hostname", help="production's public hostname")
    parser.add_argument("--archives", type=Path, default=DATA / "omi", help="the folder of the OMI archives")
    args = parser.parse_args(argv)

    project = "vendocasa-rehearsal" if args.rehearsal else "vendocasa-live"
    directory = CONFIG / project
    directory.mkdir(parents=True, exist_ok=True)
    os.chmod(CONFIG, 0o700)
    os.chmod(directory, 0o700)

    settings = dict(PROJECTS[project])
    if args.production:
        if not args.hostname or "/" in args.hostname or ":" in args.hostname:
            parser.error("--production needs --hostname, a bare hostname")
        settings["public_url"] = f"https://{args.hostname}"
        settings["site_address"] = args.hostname
        operator = read_env(CONFIG / "secrets.env")
        missing = [key for key in OPERATOR_KEYS if not operator.get(key)]
        if missing:
            raise SystemExit(f"make_secrets.py: {CONFIG / 'secrets.env'} lacks {', '.join(missing)}; "
                             "run deploy/configure.py")
    else:
        operator = {
            "ANTHROPIC_API_KEY": "rehearsal-key-never-sent",
            "SMTP_HOST": "mailpit", "SMTP_PORT": "1025", "SMTP_SECURITY": "none",
            "SMTP_USER": "", "SMTP_PASSWORD": "",
            "SMTP_SENDER": "noreply@vendocasa.test", "OWNER_EMAIL": "owner@vendocasa.test",
        }

    work = DATA / f"import-work-{project}"
    for folder in (args.archives, work):
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)

    values = generated(project, directory)
    database_url = f"postgresql+psycopg://vendocasa:{values['APP_DB_PASSWORD']}@db:5432/vendocasa"
    write_env(directory / "db.env", {key: values[key] for key in ("POSTGRES_PASSWORD", "APP_DB_PASSWORD")})
    write_env(directory / "backend.env", {"DATABASE_URL": database_url, **{k: operator[k] for k in OPERATOR_KEYS}})
    write_env(directory / "import.env", {"DATABASE_URL": database_url})
    compose = {
        "VENDOCASA_SECRETS_DIR": str(directory),
        "PUBLIC_URL": settings["public_url"],
        "WEB_PORT": settings["web_port"],
        "EDGE_SUBNET": settings["edge_subnet"],
        "EDGE_GATEWAY": settings["edge_gateway"],
        "OMI_ARCHIVES_DIR": str(args.archives),
        "OMI_WORK_DIR": str(work),
        "HOST_UID": str(os.getuid()),
        "HOST_GID": str(os.getgid()),
    }
    existing = read_env(directory / "compose.env")
    for key in ("DB_TAG", "BACKEND_TAG", "WEB_TAG"):  # written by deploy/build.sh
        if existing.get(key):
            compose[key] = existing[key]
    if args.rehearsal:
        compose["MAILPIT_PORT"] = settings["mailpit_port"]
    write_env(directory / "compose.env", compose)
    write_private(directory / "host-site.caddy",
                  render_host_site(settings["site_address"], f"127.0.0.1:{settings['web_port']}"))
    print("host-site.caddy: rendered")
    return 0


if __name__ == "__main__":
    sys.exit(main())
