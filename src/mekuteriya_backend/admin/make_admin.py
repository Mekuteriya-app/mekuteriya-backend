"""Admin accounts, from the server's terminal only (never from the app).

    uv run python -m mekuteriya_backend.admin.make_admin create   # a new admin
    uv run python -m mekuteriya_backend.admin.make_admin password # a new password
    uv run python -m mekuteriya_backend.admin.make_admin remove EMAIL
    uv run python -m mekuteriya_backend.admin.make_admin list
    uv run python -m mekuteriya_backend.admin.make_admin unlock EMAIL

create asks for an email and an admin password (hidden, twice). The admin
password is the admin's own: it is not the app's password for the same email,
and nothing in the app (change or forgot password, sign out everywhere,
delete account) touches it or the admin's sessions. password sets a new one.
remove takes the admin role away and ends that admin's open sessions at once.
unlock lets an admin sign in again at once after many wrong passwords (someone
guessing locks the email for the day); password does that too.
The admin pages sign in with the email and the admin password.
"""

import argparse
import getpass
import sys

from pydantic import EmailStr, TypeAdapter, ValidationError
from sqlalchemy import delete, or_, select
from sqlalchemy.orm import Session

from mekuteriya_backend.admin.security import ADMIN_PASSWORD_MIN, admin_password_problem
from mekuteriya_backend.database import SessionLocal
from mekuteriya_backend.models import AdminSession, RateLimitHit, User
from mekuteriya_backend.rate_limit import stored_key
from mekuteriya_backend.security import hash_password

_EMAIL = TypeAdapter(EmailStr)


def _find(db: Session, email: str) -> User | None:
    return db.scalar(select(User).where(User.email == email.strip().lower()))


def _check_password(password: str, email: str) -> None:
    problem = admin_password_problem(password, email)
    if problem is not None:
        raise SystemExit(f"{problem} Nothing was changed.")


def _unlock(db: Session, email: str) -> None:
    db.execute(
        delete(RateLimitHit).where(
            or_(
                RateLimitHit.key == stored_key(f"admin-sign-in-fail-email:{email}"),
                RateLimitHit.key.startswith(f"admin-sign-in-fail:{email}:", autoescape=True),
            )
        )
    )


def create_admin(db: Session, email: str, password: str) -> str:
    """Makes [email] an admin with its own admin [password]. An app account
    with that email keeps its app password (and its Google sign-in): the two
    are separate, and nothing in the app can change the admin one."""
    try:
        email = _EMAIL.validate_python(email.strip()).lower()
    except ValidationError:
        raise SystemExit(f"{email!r} is not an email address.") from None
    user = _find(db, email)
    if user is not None and user.is_admin:
        raise SystemExit(f"{email} is already an admin: a new password is `password`.")
    _check_password(password, email)
    if user is None:
        # An admin only: no app password (the app's "Forgot password" or
        # Google can give it one later, for the app alone).
        user = User(email=email)
        db.add(user)
    user.is_admin = True
    user.admin_password_hash = hash_password(password)
    db.commit()
    return f"{email} is now an admin, with its own admin password. Sign in at /admin."


def set_password(db: Session, email: str, password: str) -> str:
    """A new admin password; the admin's open admin sessions end."""
    user = _find(db, email)
    if user is None or not user.is_admin:
        raise SystemExit(f"No admin with the email {email}.")
    _check_password(password, user.email)
    user.admin_password_hash = hash_password(password)
    db.execute(delete(AdminSession).where(AdminSession.user_id == user.id))
    _unlock(db, user.email)
    db.commit()
    return f"New admin password set for {user.email}; it is signed out of the admin pages everywhere."


def remove_admin(db: Session, email: str) -> str:
    """Takes the admin role and password away, and ends the admin's sessions
    at once. The app account (if any) stays as it is."""
    user = _find(db, email)
    if user is None or not user.is_admin:
        raise SystemExit(f"No admin with the email {email}.")
    user.is_admin = False
    user.admin_password_hash = None
    db.execute(delete(AdminSession).where(AdminSession.user_id == user.id))
    db.commit()
    return f"{user.email} is no longer an admin."


def unlock(db: Session, email: str) -> str:
    user = _find(db, email)
    if user is None or not user.is_admin:
        raise SystemExit(f"No admin with the email {email}.")
    _unlock(db, user.email)
    db.commit()
    return f"{user.email} may sign in again now."


def admins(db: Session) -> list[str]:
    return list(db.scalars(select(User.email).where(User.is_admin).order_by(User.email)))


def _ask_password() -> str:
    password = getpass.getpass(f"Admin password (at least {ADMIN_PASSWORD_MIN} characters, hidden): ")
    if getpass.getpass("The same password again: ") != password:
        raise SystemExit("The two passwords are not the same. Nothing was changed.")
    return password


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("create", help="a new admin account (asks for email and password)")
    commands.add_parser("password", help="a new admin password")
    for name in ("remove", "unlock"):
        commands.add_parser(name).add_argument("email")
    commands.add_parser("list")
    args = parser.parse_args()
    with SessionLocal() as db:
        if args.command == "list":
            print("\n".join(admins(db)) or "No admins.")
        elif args.command == "create":
            email = input("Admin email: ")
            print(create_admin(db, email, _ask_password()))
        elif args.command == "password":
            email = input("Admin email: ")
            print(set_password(db, email, _ask_password()))
        elif args.command == "unlock":
            print(unlock(db, args.email))
        else:
            print(remove_admin(db, args.email))


if __name__ == "__main__":
    sys.exit(main())
