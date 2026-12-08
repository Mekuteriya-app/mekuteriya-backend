import uuid

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class SignUpRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)


class ConfirmSignUpRequest(BaseModel):
    email: EmailStr
    code: str = Field(pattern=r"^\d{6}$")


class EmailRequest(BaseModel):
    email: EmailStr


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    has_password: bool



class SignInRequest(BaseModel):
    email: EmailStr
    password: str = Field(max_length=128)


class AuthResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut



class VerifyResetCodeRequest(BaseModel):
    email: EmailStr
    code: str = Field(pattern=r"^\d{6}$")


class ResetTokenResponse(BaseModel):
    reset_token: str


class ResetPasswordRequest(BaseModel):
    reset_token: str
    password: str = Field(min_length=8, max_length=128)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(max_length=128)
    new_password: str = Field(min_length=8, max_length=128)


class GoogleSignInRequest(BaseModel):
    id_token: str = Field(max_length=4096)


class DeleteAccountRequest(BaseModel):
    password: str | None = Field(default=None, max_length=128)
    google_id_token: str | None = Field(default=None, max_length=4096)


# ---------- saints and the Synaxarium ----------


class Localized(BaseModel):
    """Text in both app languages. null = not available yet in that language."""

    am: str | None
    en: str | None


class SaintOut(BaseModel):
    id: str
    monthly_day: int | None
    name: Localized
    title: Localized
    about: Localized
    image_url: str | None
    major: bool


class CommemorationSummary(BaseModel):
    id: int
    position: int
    name: Localized
    major: bool
    saint_id: str | None


class CommemorationOut(CommemorationSummary):
    month: int
    day: int
    text: Localized


class CalendarDayOut(BaseModel):
    month: int
    day: int
    saint: SaintOut | None  # the monthly saint shown in the calendar
    summary: Localized


class SynaxariumDayOut(CalendarDayOut):
    commemorations: list[CommemorationSummary]
