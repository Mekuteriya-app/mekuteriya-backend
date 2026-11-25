from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from mekuteriya_backend.database import get_db
from mekuteriya_backend.dependencies import get_current_user
from mekuteriya_backend.mailer import send_sign_up_code
from mekuteriya_backend.models import PendingSignUp, User
from mekuteriya_backend.schemas import (
    AuthResponse,
    ConfirmSignUpRequest,
    EmailRequest,
    SignInRequest,
    SignUpRequest,
    UserOut,
)
from mekuteriya_backend.security import (
    DUMMY_HASH,
    create_access_token,
    generate_code,
    hash_password,
    verify_password,
)

router = APIRouter(prefix="/auth", tags=["auth"])

MAX_CODE_ATTEMPTS = 5
CODE_LIFETIME = timedelta(minutes=10)
WRONG_CODE = "The code is wrong."
CODE_EXPIRED = "The code has expired. Request a new one."
WRONG_SIGN_IN = "The email or password is incorrect."


def _auth_response(user: User) -> AuthResponse:
    return AuthResponse(
        access_token=create_access_token(user.id),
        user=UserOut.model_validate(user),
    )


def _start_code(pending: PendingSignUp) -> str:
    code = generate_code()
    pending.code_hash = hash_password(code)
    pending.expires_at = datetime.now(timezone.utc) + CODE_LIFETIME
    pending.attempts = 0
    return code


@router.post("/sign-up", status_code=status.HTTP_204_NO_CONTENT)
def sign_up(body: SignUpRequest, db: Session = Depends(get_db)) -> None:
    email = body.email.lower()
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

    send_sign_up_code(email, code)


@router.post("/resend-sign-up-code", status_code=status.HTTP_204_NO_CONTENT)
def resend_sign_up_code(body: EmailRequest, db: Session = Depends(get_db)) -> None:
    email = body.email.lower()
    pending = db.scalar(select(PendingSignUp).where(PendingSignUp.email == email))
    if pending is None:
        return
    code = _start_code(pending)
    db.commit()

    send_sign_up_code(email, code)


@router.post("/confirm-sign-up")
def confirm_sign_up(
    body: ConfirmSignUpRequest, db: Session = Depends(get_db)
) -> AuthResponse:
    email = body.email.lower()
    pending = db.scalar(select(PendingSignUp).where(PendingSignUp.email == email))
    if pending is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, WRONG_CODE)

    if (
        pending.expires_at < datetime.now(timezone.utc)
        or pending.attempts >= MAX_CODE_ATTEMPTS
    ):
        raise HTTPException(status.HTTP_410_GONE, CODE_EXPIRED)

    if not verify_password(body.code, pending.code_hash):
        pending.attempts += 1
        db.commit()
        raise HTTPException(status.HTTP_400_BAD_REQUEST, WRONG_CODE)

    user = User(email=email, password_hash=pending.password_hash)
    db.add(user)
    db.delete(pending)
    db.commit()
    return _auth_response(user)


@router.post("/sign-in")
def sign_in(body: SignInRequest, db: Session = Depends(get_db)) -> AuthResponse:
    email = body.email.lower()
    user = db.scalar(select(User).where(User.email == email))
    if user is None:
        verify_password(body.password, DUMMY_HASH)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, WRONG_SIGN_IN)

    if not verify_password(body.password, user.password_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, WRONG_SIGN_IN)

    return _auth_response(user)


@router.get("/me")
def me(user: User = Depends(get_current_user)) -> UserOut:
    return UserOut.model_validate(user)
