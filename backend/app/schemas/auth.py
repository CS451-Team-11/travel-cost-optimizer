import re

from pydantic import Field, field_validator

from app.schemas.optimize import CamelModel

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class RegisterRequest(CamelModel):
    email: str = Field(max_length=255)
    password: str = Field(min_length=8, max_length=128)
    name: str = Field(min_length=1, max_length=100)

    @field_validator("email")
    @classmethod
    def valid_email(cls, v: str) -> str:
        v = v.strip().lower()
        if not _EMAIL_RE.match(v):
            raise ValueError("Enter a valid email address.")
        return v

    @field_validator("name")
    @classmethod
    def strip_name(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Enter your name.")
        return v


class LoginRequest(CamelModel):
    email: str
    password: str

    @field_validator("email")
    @classmethod
    def normalize(cls, v: str) -> str:
        return v.strip().lower()


class UserOut(CamelModel):
    id: int
    email: str
    name: str


class AuthResponse(CamelModel):
    access_token: str
    user: UserOut


def _clean(v: str | None) -> str | None:
    v = (v or "").strip()
    return v or None


class ProfileOut(CamelModel):
    email: str
    first_name: str
    last_name: str | None = None
    bio: str | None = None


class ProfileUpdate(CamelModel):
    first_name: str = Field(max_length=100)
    last_name: str | None = Field(default=None, max_length=100)
    bio: str | None = Field(default=None, max_length=500)

    @field_validator("first_name")
    @classmethod
    def need_first_name(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Enter your first name.")
        return v

    @field_validator("last_name", "bio")
    @classmethod
    def blank_is_none(cls, v: str | None) -> str | None:
        return _clean(v)


class ChangePasswordRequest(CamelModel):
    current_password: str = Field(max_length=128)
    new_password: str = Field(min_length=8, max_length=128)
