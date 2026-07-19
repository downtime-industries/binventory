from typing import Optional

from pydantic import BaseModel

__all__ = ["Token", "TokenData", "RegisterRequest", "LoginRequest", "BillingTokenOut"]


class Token(BaseModel):
    access_token: str
    token_type: str


class TokenData(BaseModel):
    username: Optional[str] = None


class RegisterRequest(BaseModel):
    email: str
    password: str


class LoginRequest(BaseModel):
    email: str
    password: str


class BillingTokenOut(BaseModel):
    token: str
