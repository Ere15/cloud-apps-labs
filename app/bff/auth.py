"""Вход через Keycloak: OAuth 2.0 Authorization Code + PKCE.

Токены остаются в базе BFF, браузер получает только HttpOnly-cookie с номером сессии.
Если OIDC_ISSUER не задан (лаба 1), вход отключён и все работают под пользователем demo.
"""
import base64
import hashlib
import os
import secrets
from urllib.parse import urlencode

import httpx
import jwt
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import RedirectResponse, Response

from db import query

ISSUER = os.getenv("OIDC_ISSUER")  # адрес realm, каким его видит браузер
INTERNAL = os.getenv("OIDC_INTERNAL_URL", ISSUER)  # тот же realm внутри сети Docker
PUBLIC_URL = os.getenv("PUBLIC_URL", "")
CLIENT_ID = os.getenv("OIDC_CLIENT_ID", "service-bff")
CLIENT_SECRET = os.getenv("OIDC_CLIENT_SECRET", "")
SECURE = PUBLIC_URL.startswith("https://")
DEMO_USER = {"username": "demo", "roles": ["client", "master", "admin"]}

router = APIRouter(prefix="/api")
jwks = jwt.PyJWKClient(f"{INTERNAL}/protocol/openid-connect/certs") if ISSUER else None


def call_keycloak(endpoint, **form):
    try:
        return httpx.post(
            f"{INTERNAL}/protocol/openid-connect/{endpoint}",
            data=form,
            auth=(CLIENT_ID, CLIENT_SECRET),
            timeout=10,
        )
    except httpx.HTTPError:
        raise HTTPException(503, "Сервер авторизации недоступен, повторите позже")


def decode(token, **options):
    """Проверяет подпись, издателя и срок действия токена."""
    key = jwks.get_signing_key_from_jwt(token).key
    return jwt.decode(token, key, algorithms=["RS256"], issuer=ISSUER, **options)


def read_access_token(tokens):
    claims = decode(tokens["access_token"], options={"verify_aud": False})
    if claims.get("azp") != CLIENT_ID:
        raise jwt.InvalidTokenError("токен выдан другому клиенту")
    return claims["preferred_username"], claims.get("realm_access", {}).get("roles", [])


def current_user(request: Request):
    if not ISSUER:
        return DEMO_USER
    session_id = request.cookies.get("session", "")
    rows = query("SELECT *, expires_at < now() AS expired FROM sessions WHERE id = %s", session_id)
    if not rows:
        raise HTTPException(401, "Нужно войти")
    session = rows[0]
    if session["expired"]:
        answer = call_keycloak(
            "token", grant_type="refresh_token", refresh_token=session["refresh_token"]
        )
        if answer.status_code >= 500:
            raise HTTPException(503, "Сервер авторизации недоступен, повторите позже")
        if answer.status_code != 200:  # сессию завершили в Keycloak
            query("DELETE FROM sessions WHERE id = %s", session_id)
            raise HTTPException(401, "Сессия закончилась, войдите снова")
        tokens = answer.json()
        session["username"], session["roles"] = read_access_token(tokens)
        query(
            """UPDATE sessions SET roles = %s, refresh_token = %s,
               expires_at = now() + %s * interval '1 second' WHERE id = %s""",
            session["roles"], tokens["refresh_token"], tokens["expires_in"], session_id,
        )
    return {"username": session["username"], "roles": session["roles"]}


@router.get("/login")
def login():
    if not ISSUER:
        return RedirectResponse("/")
    state, nonce, verifier = (secrets.token_urlsafe(32) for _ in range(3))
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=")
    params = urlencode({
        "response_type": "code",
        "client_id": CLIENT_ID,
        "redirect_uri": f"{PUBLIC_URL}/api/callback",
        "scope": "openid",
        "state": state,
        "nonce": nonce,
        "code_challenge": challenge.decode(),
        "code_challenge_method": "S256",
    })
    response = RedirectResponse(f"{ISSUER}/protocol/openid-connect/auth?{params}")
    response.set_cookie("login", f"{state}.{nonce}.{verifier}", max_age=600, path="/api",
                        httponly=True, secure=SECURE, samesite="lax")
    return response


@router.get("/callback")
def callback(request: Request, state: str = "", code: str = ""):
    saved = request.cookies.get("login", "").split(".")
    if not code or len(saved) != 3 or not secrets.compare_digest(saved[0].encode(), state.encode()):
        raise HTTPException(400, "Вход не завершён, начните заново")
    answer = call_keycloak(
        "token",
        grant_type="authorization_code",
        code=code,
        redirect_uri=f"{PUBLIC_URL}/api/callback",
        code_verifier=saved[2],
    )
    if answer.status_code != 200:
        raise HTTPException(400, "Keycloak не принял код входа, начните заново")
    tokens = answer.json()
    if decode(tokens["id_token"], audience=CLIENT_ID).get("nonce") != saved[1]:
        raise HTTPException(400, "Вход не завершён, начните заново")
    username, roles = read_access_token(tokens)

    session_id = secrets.token_urlsafe(32)
    query("DELETE FROM sessions WHERE expires_at < now() - interval '1 day'")
    query(
        "INSERT INTO sessions VALUES (%s, %s, %s, %s, now() + %s * interval '1 second')",
        session_id, username, roles, tokens["refresh_token"], tokens["expires_in"],
    )
    response = RedirectResponse("/")
    response.delete_cookie("login", path="/api")
    response.set_cookie("session", session_id, httponly=True, secure=SECURE, samesite="lax")
    return response


@router.post("/logout")
def logout(request: Request):
    rows = query("DELETE FROM sessions WHERE id = %s RETURNING refresh_token",
                 request.cookies.get("session", ""))
    if rows:
        call_keycloak("logout", refresh_token=rows[0]["refresh_token"])
    response = Response(status_code=204)
    response.delete_cookie("session")
    return response
