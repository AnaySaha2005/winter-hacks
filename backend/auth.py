from hashlib import sha256
from secrets import token_urlsafe
from time import time
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pwdlib import PasswordHash

from backend.config import Settings, get_settings
from backend.models import SignIn, SignUp
from database.store import DynamoItem, Store, account_key, get_store

router = APIRouter(prefix="/backend", tags=["accounts"])
StoreDependency = Annotated[Store, Depends(get_store)]
SettingsDependency = Annotated[Settings, Depends(get_settings)]
passwords = PasswordHash.recommended()
dummy_hash = passwords.hash(token_urlsafe(32))
session_seconds = 8 * 60 * 60
attempt_window = 15 * 60


def digest(value: str) -> str:
    return sha256(value.encode()).hexdigest()


def cookie_name(settings: Settings) -> str:
    return "__Host-myapp_session" if settings.secure_cookie else "myapp_session"


def account_summary(account: DynamoItem) -> DynamoItem:
    return {"email": account["email"], "role": account["role"]}


def get_account(request: Request, store: StoreDependency, settings: SettingsDependency) -> DynamoItem:
    token = request.cookies.get(cookie_name(settings))
    if token and len(token) <= 128:
        session = store.get("SESSION#" + digest(token), "SESSION")
        if session and session["expiresAt"] > int(time()):
            account = store.get(account_key(session["email"]), "PROFILE")
            if account:
                return account
    raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sign in to continue.")


def new_session(request: Request, response: Response, account: DynamoItem, store: Store, settings: Settings) -> None:
    name = cookie_name(settings)
    previous = request.cookies.get(name)
    if previous and len(previous) <= 128:
        store.delete("SESSION#" + digest(previous), "SESSION")
    token = token_urlsafe(32)
    if not store.create({
        "pk": "SESSION#" + digest(token), "sk": "SESSION", "email": account["email"],
        "expiresAt": int(time()) + session_seconds,
    }):
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Could not create a session. Try again.")
    response.set_cookie(
        name, token, httponly=True, secure=settings.secure_cookie,
        samesite="lax", max_age=session_seconds, path="/",
    )


def rate_limit(store: Store, scope: str, value: str, limit: int) -> None:
    window = int(time()) // attempt_window
    if not store.count_attempt("RATE#" + scope + "#" + digest(value), str(window), (window + 1) * attempt_window, limit):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many attempts. Try again later.")


@router.post("/signup", status_code=status.HTTP_201_CREATED)
def sign_up(payload: SignUp, request: Request, response: Response, store: StoreDependency, settings: SettingsDependency):
    rate_limit(store, "signup-ip", request.client.host if request.client else "unknown", 30)
    email = payload.email.lower()
    account = {
        "pk": account_key(email), "sk": "PROFILE", "email": email,
        "password_hash": passwords.hash(payload.password), "role": payload.role,
        "phone_number": payload.phone, "description": "",
    }
    if not store.create(account):
        raise HTTPException(status.HTTP_409_CONFLICT, "An account already exists for this email.")
    new_session(request, response, account, store, settings)
    return account_summary(account)


@router.post("/signin")
def sign_in(payload: SignIn, request: Request, response: Response, store: StoreDependency, settings: SettingsDependency):
    email = payload.email.lower()
    rate_limit(store, "signin-ip", request.client.host if request.client else "unknown", 100)
    rate_limit(store, "signin-email", email, 20)
    account = store.get(account_key(email), "PROFILE")
    valid = passwords.verify(payload.password, account["password_hash"] if account else dummy_hash)
    if not account or not valid:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Email or password is incorrect.")
    new_session(request, response, account, store, settings)
    return account_summary(account)


@router.get("/session")
def session(account: Annotated[DynamoItem, Depends(get_account)]):
    return account_summary(account)


@router.post("/logout")
def logout(request: Request, response: Response, store: StoreDependency, settings: SettingsDependency):
    name = cookie_name(settings)
    token = request.cookies.get(name)
    if token and len(token) <= 128:
        store.delete("SESSION#" + digest(token), "SESSION")
    response.delete_cookie(name, path="/", secure=settings.secure_cookie, httponly=True, samesite="lax")
    return {"ok": True}
