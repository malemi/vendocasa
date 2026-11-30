"""Accounts, from the server: list them, sign them out, delete one, or open a session.

Runs inside the backend image as a one-off container of the server deployment:

    deploy/compose.sh vendocasa-live run --rm --no-deps -T backend python -m scripts.accounts list

Commands:
- list: every account's ID, address, creation, last sign-in and live sessions.
- session --email A: opens a session without sending an email, creating the
  account if needed, and prints its token, for deployment checks. The token is
  a credential: the caller keeps it out of logs.
- sign-out --email A: ends every session of the account.
- delete --email A: deletes the account, its sessions and its links. Its
  spending stays in the ledger under its ID, and an address that signs in again
  gets a new account with a new monthly allowance.
"""

from __future__ import annotations

import argparse
import asyncio
import sys

from app.database import engine
from app.services import accounts


async def run(command: str, email: str | None) -> int:
    try:
        if command == "list":
            for account_id, address, created, last, live in await accounts.list_accounts():
                last_text = last.isoformat() if last else "-"
                print(f"{account_id} {address} created={created.isoformat()} last={last_text} sessions={live}")
        elif command == "session":
            print((await accounts.open_session_for(email)).token)
        elif command == "sign-out":
            print(f"ended {await accounts.end_sessions_of(email)} sessions")
        elif command == "delete":
            print("deleted" if await accounts.delete_account(email) else "absent")
    except accounts.InvalidEmail:
        print("accounts: not a valid email address", file=sys.stderr)
        return 2
    finally:
        await engine.dispose()
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=["list", "session", "sign-out", "delete"])
    parser.add_argument("--email")
    args = parser.parse_args(argv)
    if args.command != "list" and not args.email:
        parser.error(f"{args.command} needs --email")
    return asyncio.run(run(args.command, args.email))


if __name__ == "__main__":
    sys.exit(main())
