from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator


class RegisterRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=120)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        cleaned = " ".join(value.split())
        if not cleaned:
            raise ValueError("Please enter your full name.")
        if any(ord(ch) < 32 for ch in cleaned):
            raise ValueError("Name contains invalid characters.")
        return cleaned

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: EmailStr) -> str:
        return str(value).lower()

    @field_validator("password")
    @classmethod
    def validate_password(cls, value: str) -> str:
        if len(value) < 8:
            raise ValueError("Password must be at least 8 characters long.")
        return value


class LoginRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    email: EmailStr
    password: str = Field(min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: EmailStr) -> str:
        return str(value).lower()


class ResendVerificationRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    email: EmailStr

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: EmailStr) -> str:
        return str(value).lower()


class VerifyEmailRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    type: Literal["signup", "email"] = "signup"
    token_hash: str | None = Field(default=None, min_length=1, max_length=512)
    email: EmailStr | None = None
    token: str | None = Field(default=None, min_length=1, max_length=128)

    @field_validator("token")
    @classmethod
    def clean_token(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return "".join(value.split())

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: EmailStr | None) -> str | None:
        return str(value).lower() if value is not None else None

    @model_validator(mode="after")
    def require_verification_credentials(self) -> "VerifyEmailRequest":
        has_hash = bool(self.token_hash)
        has_otp = bool(self.email and self.token)
        if not has_hash and not has_otp:
            raise ValueError(
                "Provide either a verification token_hash or both email and token."
            )
        return self


class UserOut(BaseModel):
    id: str
    email: str
    name: str
    email_verified: bool


class AuthSessionResponse(BaseModel):
    user: UserOut


class RegisterResponse(BaseModel):
    needs_verification: bool
    message: str
    user: UserOut | None = None


class MessageResponse(BaseModel):
    message: str


class HealthResponse(BaseModel):
    status: Literal["ok"]
    supabase_configured: bool
