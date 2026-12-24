from typing import Annotated

from pydantic import BaseModel, EmailStr, Field, StringConstraints

# Gli spazi ai bordi si tolgono PRIMA di controllare la lunghezza: "   " non è un nome
CompanyName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=100)]


class RegisterIn(BaseModel):
    company_name: CompanyName
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)


class LoginIn(BaseModel):
    email: EmailStr
    password: str


class RefreshIn(BaseModel):
    refresh_token: str


class CompanyOut(BaseModel):
    id: str
    name: str
    email: str


class TokenPair(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int  # secondi di validità dell'access token
    company: CompanyOut
