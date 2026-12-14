import hashlib
import os
import secrets
from datetime import datetime, timedelta, timezone
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator
from pwdlib import PasswordHash
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .database import LoginSession, User, get_db

router = APIRouter(prefix='/auth', tags=['Authentication'])
DB = Annotated[Session, Depends(get_db)]
passwords = PasswordHash.recommended()
dummy_hash = passwords.hash(secrets.token_urlsafe(32))
COOKIE = 'nextstep_session'
SESSION_SECONDS = 60 * 60 * 24


class Credentials(BaseModel):
    email: EmailStr = Field(max_length=254)
    password: str = Field(min_length=8, max_length=128)

    @field_validator('email')
    @classmethod
    def normalize_email(cls, value):
        return value.lower()


class Registration(Credentials):
    name: str = Field(min_length=1, max_length=100)
    role: Literal['seeker', 'employer']
    company_name: str | None = Field(default=None, max_length=100)

    @field_validator('name', 'company_name', mode='before')
    @classmethod
    def strip_text(cls, value):
        return value.strip() if isinstance(value, str) else value

    @model_validator(mode='after')
    def validate_company(self):
        if self.role == 'employer' and not self.company_name:
            raise ValueError('Company name is required for employers.')
        if self.role == 'seeker':
            self.company_name = None
        return self


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    email: str
    role: Literal['seeker', 'employer']
    company_name: str | None


def fingerprint(token):
    return hashlib.sha256(token.encode()).hexdigest()


def create_session(db, user, response):
    now = datetime.now(timezone.utc)
    db.execute(delete(LoginSession).where(LoginSession.expires_at <= now))
    token = secrets.token_urlsafe(32)
    db.add(LoginSession(token_hash=fingerprint(token), user_id=user.id,
                        expires_at=now + timedelta(seconds=SESSION_SECONDS)))
    db.commit()
    response.set_cookie(COOKIE, token, max_age=SESSION_SECONDS, httponly=True,
                        secure=os.getenv('COOKIE_SECURE', 'false') == 'true',
                        samesite='lax', path='/')


def current_user(request: Request, db: DB):
    token = request.cookies.get(COOKIE)
    session = db.get(LoginSession, fingerprint(token)) if token else None
    if not session or session.expires_at <= datetime.now(timezone.utc):
        raise HTTPException(401, 'Please log in to continue.')
    user = db.get(User, session.user_id)
    if user is None:
        raise HTTPException(401, 'Please log in to continue.')
    return user


@router.post('/register', response_model=UserOut, status_code=201)
def register(data: Registration, response: Response, request: Request, db: DB):
    user = User(name=data.name, email=str(data.email), role=data.role,
                company_name=data.company_name, password_hash=passwords.hash(data.password))
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'An account with this email already exists.')
    old_token = request.cookies.get(COOKIE)
    if old_token:
        db.execute(delete(LoginSession).where(LoginSession.token_hash == fingerprint(old_token)))
    create_session(db, user, response)
    return user


@router.post('/login', response_model=UserOut)
def login(data: Credentials, response: Response, request: Request, db: DB):
    user = db.scalar(select(User).where(User.email == str(data.email)))
    valid = passwords.verify(data.password, user.password_hash if user else dummy_hash)
    if not user or not valid:
        raise HTTPException(401, 'Incorrect email or password.')
    old_token = request.cookies.get(COOKIE)
    if old_token:
        db.execute(delete(LoginSession).where(LoginSession.token_hash == fingerprint(old_token)))
    create_session(db, user, response)
    return user


@router.get('/me', response_model=UserOut)
def me(user: Annotated[User, Depends(current_user)]):
    return user


@router.post('/logout', status_code=204)
def logout(request: Request, response: Response, db: DB):
    token = request.cookies.get(COOKIE)
    if token:
        db.execute(delete(LoginSession).where(LoginSession.token_hash == fingerprint(token)))
        db.commit()
    response.delete_cookie(COOKIE, path='/')
