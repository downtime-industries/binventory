from pydantic import BaseModel

__all__ = ["Token", "RegisterRequest", "LoginRequest", "BillingTokenOut"]


class Token(BaseModel):
    access_token: str
    token_type: str


class RegisterRequest(BaseModel):
    email: str
    password: str


class LoginRequest(BaseModel):
    email: str
    password: str
    # Only for accounts with two-factor sign-in: from the app, or a recovery code.
    code: str = ""


class BillingTokenOut(BaseModel):
    token: str
