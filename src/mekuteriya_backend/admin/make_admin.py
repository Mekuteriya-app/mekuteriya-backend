"""Marks an account as admin, from the server's terminal (never from the app).

    uv run python -m mekuteriya_backend.admin.make_admin add EMAIL
    uv run python -m mekuteriya_backend.admin.make_admin remove EMAIL
    uv run python -m mekuteriya_backend.admin.make_admin list

The account must exist and have a password (sign up in the app with email and
password first): the admin pages sign in with email and password only.
Removing ends that admin's open sessions at once.
"""

import argparse
import sys

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from mekuteriya_backend.database import SessionLocal
from mekuteriya_backend.models import AdminSession, User


def set_admin(db: Session, email: str, admin: bool) -> str:
    user = db.scalar(select(User).where(User.email == email.strip().lower()))
    if user is None:
        raise SystemExit(f"No account with the email {email}.")
    if admin and user.password_hash is None:
        raise SystemExit(f"{email} has no password (Google only): set one in the app first.")
    user.is_admin = admin
    if not admin:
        db.execute(delete(AdminSession).where(AdminSession.user_id == user.id))
    db.commit()
    return f"{user.email} is {'now' if admin else 'no longer'} an admin."


def admins(db: Session) -> list[str]:
    return list(db.scalars(select(User.email).where(User.is_admin).order_by(User.email)))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("add", "remove"):
        commands.add_parser(name).add_argument("email")
    commands.add_parser("list")
    args = parser.parse_args()
    with SessionLocal() as db:
        if args.command == "list":
            print("\n".join(admins(db)) or "No admins.")
        else:
            print(set_admin(db, args.email, args.command == "add"))


if __name__ == "__main__":
    sys.exit(main())
