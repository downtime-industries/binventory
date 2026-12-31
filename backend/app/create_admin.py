"""Creates the account for an address in ADMIN_EMAILS, which can't be
registered from the sign-up page:

    python -m app.create_admin you@example.com
"""

import argparse
import asyncio
import getpass
import sys

from .core import config
from .database import init_db
from .database import session as database
from .services.workspaces import AuthError, register_user


async def _create(email: str, password: str) -> None:
    await init_db()
    async with database.AsyncSessionLocal() as session:
        await register_user(session, email, password, allow_admin=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.create_admin", description=__doc__.split(":")[0])
    parser.add_argument("email")
    email = parser.parse_args(argv).email.strip().lower()

    if email not in config.ADMIN_EMAILS:
        print(f"{email} isn't in ADMIN_EMAILS. Add it there first, then run this again.", file=sys.stderr)
        return 1

    password = getpass.getpass("Password (at least 8 characters): ")
    if password != getpass.getpass("Password again: "):
        print("The passwords don't match.", file=sys.stderr)
        return 1

    try:
        asyncio.run(_create(email, password))
    except AuthError as exc:
        print(exc, file=sys.stderr)
        return 1
    print(f"Created {email}. Sign in, then open /admin.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
