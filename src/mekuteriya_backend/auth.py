from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, status
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from mekuteriya_backend import rate_limit
from mekuteriya_backend.config import settings
from mekuteriya_backend.database import get_db
from mekuteriya_backend.dependencies import (
    get_current_session,
    get_current_user,
    never_cache,
)
from mekuteriya_backend.google_auth import GoogleTokenError, verify_google_id_token
from mekuteriya_backend.mailer import (
    CODE_MINUTES,
    send_account_exists,
    send_password_changed,
    send_password_reset_code,
    send_sign_up_code,
)
from mekuteriya_backend.models import (
    AppInstall,
    ChurchSuggestion,
    Feedback,
    PasswordReset,
    PendingSignUp,
    Reminder,
    User,
    UserSession,
)
from mekuteriya_backend.rate_limit import client_ip
from mekuteriya_backend.schemas import (
    AuthResponse,
    ChangePasswordRequest,
    ConfirmSignUpRequest,
    DeleteAccountRequest,
    EmailRequest,
    GoogleSignInRequest,
    ResetPasswordRequest,
    ResetTokenResponse,
    SignInRequest,
    SignUpRequest,
    UserOut,
    VerifyResetCodeRequest,
)
from mekuteriya_backend.security import (
    DUMMY_HASH,
    code_matches,
    create_access_token,
    create_reset_token,
    generate_code,
    hash_code,
    hash_password,
    read_reset_token,
    reset_stamp,
    verify_and_upgrade_password,
    verify_password,
)

# Account answers hold tokens and the user's email: never kept by any cache.
router = APIRouter(prefix="/auth", tags=["auth"], dependencies=[Depends(never_cache)])

MAX_CODE_ATTEMPTS = 5
CODE_LIFETIME = timedelta(minutes=CODE_MINUTES)  # the emails say the same
# One answer for a wrong, expired or used-up code, and for an email with no
# code at all: a different answer would tell who has an account.
WRONG_CODE = "The code is wrong or has expired. Check it, or request a new one."
WRONG_SIGN_IN = "The email or password is incorrect."
RESET_EXPIRED = "This password reset has expired. Start again."
WRONG_CURRENT_PASSWORD = "The current password is wrong."
WRONG_PASSWORD = "The password is wrong."
NO_PASSWORD_YET = 'Your account has no password yet. Use "Forgot password" to create one.'
GOOGLE_FAILED = "Google sign-in failed. Try again."
GOOGLE_OTHER_ACCOUNT = "This email is already linked to a different Google account."
CONFIRM_IDENTITY = "Confirm with your password or with Google."
CONFIRM_WITH_GOOGLE_AGAIN = "Please confirm with Google again."
GOOGLE_CONFIRM_MAX_AGE = timedelta(minutes=10)


# ---------- helpers ----------


def _start_session(user: User, db: Session) -> AuthResponse:
    session = UserSession(
        user_id=user.id,
        expires_at=datetime.now(UTC) + timedelta(days=settings.session_idle_days),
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


def _new_code() -> tuple[str, str]:
    """A new 6-digit code and its hash."""
    code = generate_code()
    return code, hash_code(code)


def _set_code(row: PendingSignUp | PasswordReset, code_hash: str) -> None:
    row.code_hash = code_hash
    row.expires_at = datetime.now(UTC) + CODE_LIFETIME
    row.attempts = 0


def _code_fail_limits(request: Request, email: str) -> tuple[tuple[str, rate_limit.Rule], ...]:
    """Wrong codes are counted per email from this address, and per address.
    Not per email alone: then anyone could use up a real user's tries from
    elsewhere. Guessing stays bounded: 5 tries per code, 5 codes an hour."""
    ip = client_ip(request)
    return (
        (f"code-fail:{email}:{ip}", rate_limit.CODE_FAILS),
        (f"code-fail-ip:{ip}", rate_limit.CODE_FAILS_PER_IP),
    )


def _reserve_code_try(db: Session, request: Request, email: str) -> list[int]:
    """Counts this code try as wrong before checking it (see rate_limit.reserve)."""
    return rate_limit.reserve(db, *_code_fail_limits(request, email))


def _code_matches(row: PendingSignUp | PasswordReset | None, code: str, db: Session) -> bool:
    """Whether [code] is the row's live code. The try is counted in the
    database in one step before the code is compared (attempts = attempts + 1,
    only while tries are left and the code is live): requests sent all at
    once each take one of the 5 tries, never more."""
    if row is None:
        code_matches(code, None)  # the same work, so the same time
        return False
    model = type(row)
    stored = db.execute(
        update(model)
        .where(
            model.id == row.id,
            model.attempts < MAX_CODE_ATTEMPTS,
            model.expires_at > func.now(),
        )
        .values(attempts=model.attempts + 1)
        .returning(model.code_hash)
    ).scalar_one_or_none()
    db.commit()
    return code_matches(code, stored) and stored is not None


def _wrong_code() -> HTTPException:
    return HTTPException(status.HTTP_400_BAD_REQUEST, WRONG_CODE)


def _check_password(
    db: Session, user: User, password: str, message: str
) -> None:
    stored_hash = user.password_hash
    tries = rate_limit.reserve(db, (f"password-fail:{user.id}", rate_limit.PASSWORD_FAILS))
    if not verify_password(password, stored_hash or DUMMY_HASH) or stored_hash is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, message)
    rate_limit.release(db, tries)


def _confirm_with_google(user: User, id_token: str) -> None:
    """The user just signed in with Google again, to prove it is really them."""
    try:
        google = verify_google_id_token(id_token)
    except GoogleTokenError:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, GOOGLE_FAILED) from None
    too_old = google.issued_at < datetime.now(UTC) - GOOGLE_CONFIRM_MAX_AGE
    if google.sub != user.google_sub or too_old:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, CONFIRM_WITH_GOOGLE_AGAIN)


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
    # The slow hashing happens on every request, so the answer takes the same
    # time whether or not this email already has an account.
    password_hash = hash_password(body.password)
    code, code_hash = _new_code()

    if db.scalar(select(User).where(User.email == email)):
        background_tasks.add_task(send_account_exists, email)
        return

    pending = db.scalar(select(PendingSignUp).where(PendingSignUp.email == email))
    if pending is None:
        pending = PendingSignUp(email=email)
        db.add(pending)
    pending.password_hash = password_hash
    _set_code(pending, code_hash)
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
    code, code_hash = _new_code()  # always, so every answer takes the same time
    pending = db.scalar(select(PendingSignUp).where(PendingSignUp.email == email))
    if pending is None:
        return
    _set_code(pending, code_hash)
    db.commit()

    background_tasks.add_task(send_sign_up_code, email, code)


@router.post("/confirm-sign-up")
def confirm_sign_up(
    body: ConfirmSignUpRequest, request: Request, db: Session = Depends(get_db)
) -> AuthResponse:
    email = body.email.lower()
    tries = _reserve_code_try(db, request, email)
    pending = db.scalar(select(PendingSignUp).where(PendingSignUp.email == email))
    pending_hash = pending.password_hash if pending else None
    code_ok = _code_matches(pending, body.code, db)
    # Someone else may have signed up again with this email in the meantime,
    # choosing their own password: only the password chosen with this code
    # may create the account. Checked even without a row, so every answer
    # takes the same time.
    password_ok = verify_password(body.password, pending_hash or DUMMY_HASH)
    if pending_hash is None or not code_ok or not password_ok:
        raise _wrong_code()

    rate_limit.release(db, tries)
    user = User(email=email, password_hash=pending_hash)
    db.add(user)
    db.execute(delete(PendingSignUp).where(PendingSignUp.email == email))
    try:
        db.commit()
    except IntegrityError:
        # The same code sent twice at once (a double tap or a retry): the other
        # request made the account a moment ago. Same password: sign in to it.
        db.rollback()
        user = db.scalar(select(User).where(User.email == email))
        if user is None or user.password_hash != pending_hash:
            raise _wrong_code() from None
    return _start_session(user, db)


# ---------- sign in / sign out ----------


@router.post("/sign-in")
def sign_in(
    body: SignInRequest, request: Request, db: Session = Depends(get_db)
) -> AuthResponse:
    email = body.email.lower()
    ip = client_ip(request)
    # Wrong passwords for this email from this address block quickly; from
    # everywhere together only after many, so nobody can easily lock a real
    # user out from their own computer, while guessing stays bounded.
    tries = rate_limit.reserve(
        db,
        (f"sign-in-fail:{email}:{ip}", rate_limit.SIGN_IN_FAILS),
        (f"sign-in-fail:{email}", rate_limit.SIGN_IN_FAILS_PER_EMAIL),
        (f"sign-in-fail-ip:{ip}", rate_limit.SIGN_IN_FAILS_PER_IP),
    )

    user = db.scalar(select(User).where(User.email == email))
    stored_hash = user.password_hash if user else None
    db.commit()  # hand the connection back while the slow check runs
    password_ok, upgraded_hash = verify_and_upgrade_password(
        body.password, stored_hash or DUMMY_HASH
    )
    if user is None or stored_hash is None or not password_ok:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, WRONG_SIGN_IN)

    rate_limit.release(db, tries)
    if upgraded_hash is not None:
        user.password_hash = upgraded_hash  # saved with the new session
    return _start_session(user, db)


@router.post("/google")
def sign_in_with_google(
    body: GoogleSignInRequest, request: Request, db: Session = Depends(get_db)
) -> AuthResponse:
    if not settings.google_client_ids:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "Google sign-in is not available."
        )
    tries = rate_limit.reserve(
        db, (f"google-fail-ip:{client_ip(request)}", rate_limit.SIGN_IN_FAILS_PER_IP)
    )
    try:
        google = verify_google_id_token(body.id_token)
    except GoogleTokenError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, GOOGLE_FAILED) from None
    rate_limit.release(db, tries)

    user = db.scalar(select(User).where(User.google_sub == google.sub))
    if user is None:
        user = db.scalar(select(User).where(User.email == google.email))
        if user is None:
            user = User(email=google.email)
            db.add(user)
        elif user.google_sub is not None:
            raise HTTPException(status.HTTP_409_CONFLICT, GOOGLE_OTHER_ACCOUNT)
        user.google_sub = google.sub
        db.execute(delete(PendingSignUp).where(PendingSignUp.email == google.email))
        try:
            db.commit()
        except IntegrityError:
            # Two first sign-ins at once (a double tap): the other one made or
            # linked the account a moment ago.
            db.rollback()
            user = db.scalar(select(User).where(User.google_sub == google.sub))
            if user is None:
                raise HTTPException(status.HTTP_409_CONFLICT, GOOGLE_OTHER_ACCOUNT) from None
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
    code, code_hash = _new_code()  # always, so every answer takes the same time
    user = db.scalar(select(User).where(User.email == email))
    if user is None:
        return

    reset = db.scalar(select(PasswordReset).where(PasswordReset.user_id == user.id))
    if reset is None:
        reset = PasswordReset(user_id=user.id)
        db.add(reset)
    _set_code(reset, code_hash)
    reset.verified_at = None
    db.commit()

    background_tasks.add_task(send_password_reset_code, email, code)


@router.post("/verify-reset-code")
def verify_reset_code(
    body: VerifyResetCodeRequest, request: Request, db: Session = Depends(get_db)
) -> ResetTokenResponse:
    email = body.email.lower()
    tries = _reserve_code_try(db, request, email)
    reset = db.scalar(select(PasswordReset).join(User).where(User.email == email))
    # Checked with or without a reset, so an unknown email takes the same time.
    if not _code_matches(reset, body.code, db) or reset is None:
        raise _wrong_code()

    rate_limit.release(db, tries)
    reset.verified_at = datetime.now(UTC)
    reset.attempts = MAX_CODE_ATTEMPTS  # a code gives one reset token, not more
    db.commit()
    return ResetTokenResponse(reset_token=create_reset_token(reset.user_id, reset.verified_at))


@router.post("/reset-password", status_code=status.HTTP_204_NO_CONTENT)
def reset_password(
    body: ResetPasswordRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
) -> None:
    token = read_reset_token(body.reset_token)
    reset = (
        db.scalar(select(PasswordReset).where(PasswordReset.user_id == token[0]))
        if token
        else None
    )
    if (
        token is None
        or reset is None
        or reset.verified_at is None
        or reset_stamp(reset.verified_at) != token[1]  # an older code's token
    ):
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
    if not user.has_password:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, NO_PASSWORD_YET)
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
    if body.google_id_token is not None:
        _confirm_with_google(user, body.google_id_token)
    elif body.password is not None:
        _check_password(db, user, body.password, WRONG_PASSWORD)
    else:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, CONFIRM_IDENTITY)

    if user.is_admin:
        # The admin role and its own password are not the app's to delete
        # (only make_admin remove): everything of the app account goes, as
        # below, and the admin pages stay as they were.
        _delete_app_side(db, user)
    else:
        db.delete(user)
    db.commit()


def _delete_app_side(db: Session, user: User) -> None:
    """What deleting the account removes (the CASCADE / SET NULL of its rows)."""
    for model in (PasswordReset, UserSession, ChurchSuggestion, Feedback, Reminder):
        db.execute(delete(model).where(model.user_id == user.id))
    db.execute(update(AppInstall).where(AppInstall.user_id == user.id).values(user_id=None))
    user.password_hash = None
    user.google_sub = None
