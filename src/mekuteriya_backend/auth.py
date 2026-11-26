from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, status
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from mekuteriya_backend import rate_limit
from mekuteriya_backend.config import settings
from mekuteriya_backend.database import get_db
from mekuteriya_backend.dependencies import get_current_session, get_current_user
from mekuteriya_backend.mailer import (
    send_password_changed,
    send_password_reset_code,
    send_sign_up_code,
)
from mekuteriya_backend.models import PasswordReset, PendingSignUp, User, UserSession
from mekuteriya_backend.rate_limit import client_ip
from mekuteriya_backend.schemas import (
    AuthResponse,
    ChangePasswordRequest,
    ConfirmSignUpRequest,
    DeleteAccountRequest,
    EmailRequest,
    ResetPasswordRequest,
    ResetTokenResponse,
    SignInRequest,
    SignUpRequest,
    UserOut,
    VerifyResetCodeRequest,
)
from mekuteriya_backend.security import (
    DUMMY_HASH,
    create_access_token,
    create_reset_token,
    generate_code,
    hash_password,
    read_reset_token,
    verify_password,
)

router = APIRouter(prefix="/auth", tags=["auth"])

MAX_CODE_ATTEMPTS = 5
CODE_LIFETIME = timedelta(minutes=10)
WRONG_CODE = "The code is wrong."
CODE_EXPIRED = "The code has expired. Request a new one."
WRONG_SIGN_IN = "The email or password is incorrect."
RESET_EXPIRED = "This password reset has expired. Start again."
WRONG_CURRENT_PASSWORD = "The current password is wrong."
WRONG_PASSWORD = "The password is wrong."


# ---------- helpers ----------


def _start_session(user: User, db: Session) -> AuthResponse:
    session = UserSession(
        user_id=user.id,
        expires_at=datetime.now(timezone.utc)
        + timedelta(days=settings.access_token_lifetime_days),
    )
    db.add(session)
    db.commit()
    return AuthResponse(
        access_token=create_access_token(user.id, session.id),
        user=UserOut.model_validate(user),
    )


def _limit_code_sending(db: Session, request: Request, email: str) -> None:
    rate_limit.limit(db, f"code-send-ip:{client_ip(request)}", rate_limit.CODE_SENDS_PER_IP)
    rate_limit.limit(
        db, f"code-send:{email}", rate_limit.CODE_COOLDOWN, rate_limit.CODE_SENDS
    )


def _start_code(row: PendingSignUp | PasswordReset) -> str:
    code = generate_code()
    row.code_hash = hash_password(code)
    row.expires_at = datetime.now(timezone.utc) + CODE_LIFETIME
    row.attempts = 0
    return code


def _check_code_limits(db: Session, request: Request, email: str) -> None:
    rate_limit.check(db, f"code-fail:{email}", rate_limit.CODE_FAILS)
    rate_limit.check(db, f"code-fail-ip:{client_ip(request)}", rate_limit.CODE_FAILS_PER_IP)


def _code_matches(row: PendingSignUp | PasswordReset, code: str, db: Session) -> bool:
    if (
        row.expires_at < datetime.now(timezone.utc)
        or row.attempts >= MAX_CODE_ATTEMPTS
    ):
        raise HTTPException(status.HTTP_410_GONE, CODE_EXPIRED)

    if verify_password(code, row.code_hash):
        return True
    row.attempts += 1
    db.commit()
    return False


def _wrong_code(db: Session, request: Request, email: str) -> HTTPException:
    rate_limit.record(db, f"code-fail:{email}")
    rate_limit.record(db, f"code-fail-ip:{client_ip(request)}")
    return HTTPException(status.HTTP_400_BAD_REQUEST, WRONG_CODE)


def _check_password(
    db: Session, user: User, password: str, message: str
) -> None:
    key = f"password-fail:{user.id}"
    rate_limit.check(db, key, rate_limit.PASSWORD_FAILS)
    if not verify_password(password, user.password_hash):
        rate_limit.record(db, key)
        raise HTTPException(status.HTTP_400_BAD_REQUEST, message)


# ---------- sign up ----------


@router.post("/sign-up", status_code=status.HTTP_204_NO_CONTENT)
def sign_up(
    body: SignUpRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
) -> None:
    email = body.email.lower()
    _limit_code_sending(db, request, email)
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(
            status.HTTP_409_CONFLICT, "An account with this email already exists."
        )

    pending = db.scalar(select(PendingSignUp).where(PendingSignUp.email == email))
    if pending is None:
        pending = PendingSignUp(email=email)
        db.add(pending)
    pending.password_hash = hash_password(body.password)
    code = _start_code(pending)
    db.commit()

    background_tasks.add_task(send_sign_up_code, email, code)


@router.post("/resend-sign-up-code", status_code=status.HTTP_204_NO_CONTENT)
def resend_sign_up_code(
    body: EmailRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
) -> None:
    email = body.email.lower()
    _limit_code_sending(db, request, email)
    pending = db.scalar(select(PendingSignUp).where(PendingSignUp.email == email))
    if pending is None:
        return
    code = _start_code(pending)
    db.commit()

    background_tasks.add_task(send_sign_up_code, email, code)


@router.post("/confirm-sign-up")
def confirm_sign_up(
    body: ConfirmSignUpRequest, request: Request, db: Session = Depends(get_db)
) -> AuthResponse:
    email = body.email.lower()
    _check_code_limits(db, request, email)
    pending = db.scalar(select(PendingSignUp).where(PendingSignUp.email == email))
    if pending is None or not _code_matches(pending, body.code, db):
        raise _wrong_code(db, request, email)

    user = User(email=email, password_hash=pending.password_hash)
    db.add(user)
    db.delete(pending)
    db.commit()
    return _start_session(user, db)


# ---------- sign in / sign out ----------


@router.post("/sign-in")
def sign_in(
    body: SignInRequest, request: Request, db: Session = Depends(get_db)
) -> AuthResponse:
    email = body.email.lower()
    email_key = f"sign-in-fail:{email}"
    ip_key = f"sign-in-fail-ip:{client_ip(request)}"
    rate_limit.check(db, email_key, rate_limit.SIGN_IN_FAILS)
    rate_limit.check(db, ip_key, rate_limit.SIGN_IN_FAILS_PER_IP)

    user = db.scalar(select(User).where(User.email == email))
    password_ok = verify_password(
        body.password, user.password_hash if user else DUMMY_HASH
    )
    if user is None or not password_ok:
        rate_limit.record(db, email_key)
        rate_limit.record(db, ip_key)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, WRONG_SIGN_IN)

    return _start_session(user, db)


@router.get("/me")
def me(user: User = Depends(get_current_user)) -> UserOut:
    return UserOut.model_validate(user)


@router.post("/sign-out", status_code=status.HTTP_204_NO_CONTENT)
def sign_out(
    session: UserSession = Depends(get_current_session),
    db: Session = Depends(get_db),
) -> None:
    db.delete(session)
    db.commit()


@router.post("/sign-out-everywhere", status_code=status.HTTP_204_NO_CONTENT)
def sign_out_everywhere(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    db.execute(delete(UserSession).where(UserSession.user_id == user.id))
    db.commit()


# ---------- forgot password ----------


@router.post("/forgot-password", status_code=status.HTTP_204_NO_CONTENT)
def forgot_password(
    body: EmailRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
) -> None:
    email = body.email.lower()
    _limit_code_sending(db, request, email)
    user = db.scalar(select(User).where(User.email == email))
    if user is None:
        return

    reset = db.scalar(select(PasswordReset).where(PasswordReset.user_id == user.id))
    if reset is None:
        reset = PasswordReset(user_id=user.id)
        db.add(reset)
    code = _start_code(reset)
    reset.verified_at = None
    db.commit()

    background_tasks.add_task(send_password_reset_code, email, code)


@router.post("/verify-reset-code")
def verify_reset_code(
    body: VerifyResetCodeRequest, request: Request, db: Session = Depends(get_db)
) -> ResetTokenResponse:
    email = body.email.lower()
    _check_code_limits(db, request, email)
    reset = db.scalar(select(PasswordReset).join(User).where(User.email == email))
    if reset is None or not _code_matches(reset, body.code, db):
        raise _wrong_code(db, request, email)

    reset.verified_at = datetime.now(timezone.utc)
    db.commit()
    return ResetTokenResponse(reset_token=create_reset_token(reset.user_id))


@router.post("/reset-password", status_code=status.HTTP_204_NO_CONTENT)
def reset_password(
    body: ResetPasswordRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
) -> None:
    user_id = read_reset_token(body.reset_token)
    reset = (
        db.scalar(select(PasswordReset).where(PasswordReset.user_id == user_id))
        if user_id
        else None
    )
    if reset is None or reset.verified_at is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, RESET_EXPIRED)

    user = db.get_one(User, reset.user_id)
    user.password_hash = hash_password(body.password)
    db.execute(delete(UserSession).where(UserSession.user_id == user.id))
    db.delete(reset)
    db.commit()

    background_tasks.add_task(send_password_changed, user.email)


# ---------- signed-in account actions ----------


@router.post("/change-password", status_code=status.HTTP_204_NO_CONTENT)
def change_password(
    body: ChangePasswordRequest,
    background_tasks: BackgroundTasks,
    session: UserSession = Depends(get_current_session),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    _check_password(db, user, body.current_password, WRONG_CURRENT_PASSWORD)

    user.password_hash = hash_password(body.new_password)
    db.execute(
        delete(UserSession).where(
            UserSession.user_id == user.id, UserSession.id != session.id
        )
    )
    db.commit()

    background_tasks.add_task(send_password_changed, user.email)


@router.post("/delete-account", status_code=status.HTTP_204_NO_CONTENT)
def delete_account(
    body: DeleteAccountRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    _check_password(db, user, body.password, WRONG_PASSWORD)

    db.delete(user)
    db.commit()
