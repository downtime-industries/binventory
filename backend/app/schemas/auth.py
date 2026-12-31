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


class BillingTokenOut(BaseModel):
    token: str
