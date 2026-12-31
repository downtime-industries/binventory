from pydantic import BaseModel

__all__ = ["PasswordChange", "PasswordConfirm", "TwoFactorOff", "TwoFactorOn", "TwoFactorResult", "TwoFactorSetup"]


class PasswordConfirm(BaseModel):
    password: str


class PasswordChange(BaseModel):
    password: str
    new_password: str


class TwoFactorSetup(BaseModel):
    secret: str
    # A data: address of the QR code to scan.
    qr: str


class TwoFactorOn(BaseModel):
    password: str
    secret: str
    code: str


class TwoFactorResult(BaseModel):
    # The change signs out every session, so this one needs a new token.
    access_token: str
    recovery_codes: list[str]


class TwoFactorOff(BaseModel):
    password: str
    code: str
