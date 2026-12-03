from ninja import Schema
from pydantic import Field


class RegisterIn(Schema):
    username: str = Field(min_length=1, max_length=150)
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=128)


class LoginIn(Schema):
    login: str = Field(min_length=1, max_length=254, description="Username or email address")
    password: str = Field(min_length=1, max_length=128)


class UserOut(Schema):
    id: int
    username: str
    email: str
