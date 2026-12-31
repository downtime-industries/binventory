"""Sets a new password for an account whose owner can't sign in:

    python -m app.reset_password you@example.com

Add --turn-off-two-factor if they have lost their phone and recovery codes too.
"""

import argparse
import asyncio
import getpass
import sys

from .database import init_db
from .database import session as database
from .services.security import SecurityError, set_password
from .services.workspaces import get_user_by_email


async def _reset(email: str, password: str, turn_off_two_factor: bool) -> bool:
    """Returns whether two-factor sign-in is still on."""
    await init_db()
    async with database.AsyncSessionLocal() as session:
        user = await get_user_by_email(session, email)
        if user is None:
            raise SecurityError(f"There's no account for {email}.")
        if user.password_hash is None:
            raise SecurityError(f"{email} signs in with GitHub and has no password.")
        await set_password(session, user, password, forget_two_factor=turn_off_two_factor)
        return user.totp_secret is not None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.reset_password", description=__doc__.split(":")[0])
    parser.add_argument("email")
    parser.add_argument("--turn-off-two-factor", action="store_true")
    args = parser.parse_args(argv)
    email = args.email.strip().lower()

    password = getpass.getpass("New password (at least 8 characters): ")
    if password != getpass.getpass("New password again: "):
        print("The passwords don't match.", file=sys.stderr)
        return 1
    try:
        still_on = asyncio.run(_reset(email, password, args.turn_off_two_factor))
    except SecurityError as exc:
        print(exc, file=sys.stderr)
        return 1
    print(f"Changed the password for {email} and signed it out everywhere.")
    if still_on:
        print("Two-factor sign-in is still on. If the phone is lost, run this again with --turn-off-two-factor.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
