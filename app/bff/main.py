"""BFF сервиса заявок на ремонт: права, заявки и состояние узлов стенда."""
import os
from contextlib import asynccontextmanager
from typing import Literal

import httpx
import jwt
import psycopg
from fastapi import Depends, FastAPI, HTTPException
from fastapi.responses import JSONResponse
from psycopg_pool import PoolTimeout
from pydantic import BaseModel, Field

import auth
from auth import current_user
from db import create_schema, pool, query


@asynccontextmanager
async def lifespan(app):
    create_schema()
    pool.open()
    yield
    pool.close()


app = FastAPI(title="Заявки на ремонт", lifespan=lifespan, docs_url="/api/docs",
              openapi_url="/api/openapi.json")
app.include_router(auth.router)


@app.exception_handler(psycopg.OperationalError)
@app.exception_handler(psycopg.errors.ReadOnlySqlTransaction)
@app.exception_handler(PoolTimeout)
def database_down(request, error):
    return JSONResponse({"detail": "База переключается на другой узел, повторите через минуту"}, 503)


@app.exception_handler(jwt.PyJWTError)
def bad_token(request, error):
    return JSONResponse({"detail": "Не удалось проверить токен, войдите снова"}, 401)


def require(*roles):
    """Пускает пользователя, если у него есть хотя бы одна из ролей."""
    def check(user=Depends(current_user)):
        if not set(roles) & set(user["roles"]):
            raise HTTPException(403, "Недостаточно прав")
        return user
    return check


class NewTicket(BaseModel):
    device: str = Field(min_length=2, max_length=100)
    problem: str = Field(min_length=2, max_length=500)


class NewStatus(BaseModel):
    status: Literal["new", "in_progress", "done"]


@app.get("/api/me")
def me(user=Depends(current_user)):
    return {**user, "login_enabled": bool(auth.ISSUER)}


@app.get("/api/tickets")
def list_tickets(user=Depends(require("client", "master", "admin"))):
    if {"master", "admin"} & set(user["roles"]):
        return query("SELECT * FROM tickets ORDER BY id DESC LIMIT 100")
    return query("SELECT * FROM tickets WHERE client = %s ORDER BY id DESC LIMIT 100",
                 user["username"])


@app.post("/api/tickets", status_code=201)
def create_ticket(ticket: NewTicket, user=Depends(require("client", "admin"))):
    return query("INSERT INTO tickets (device, problem, client) VALUES (%s, %s, %s) RETURNING *",
                 ticket.device, ticket.problem, user["username"])[0]


@app.patch("/api/tickets/{ticket_id}")
def change_status(ticket_id: int, body: NewStatus, user=Depends(require("master", "admin"))):
    rows = query("UPDATE tickets SET status = %s, master = %s WHERE id = %s RETURNING *",
                 body.status, user["username"], ticket_id)
    if not rows:
        raise HTTPException(404, "Заявка не найдена")
    return rows[0]


@app.delete("/api/tickets/{ticket_id}", status_code=204)
def delete_ticket(ticket_id: int, user=Depends(require("admin"))):
    if not query("DELETE FROM tickets WHERE id = %s RETURNING id", ticket_id):
        raise HTTPException(404, "Заявка не найдена")


@app.get("/api/nodes")
def nodes(user=Depends(current_user)):
    """Состояние узлов: кластер Patroni в лабе 1, реплики Keycloak в лабе 2."""
    for name in filter(None, os.getenv("PATRONI_NODES", "").split(",")):
        try:
            members = httpx.get(f"http://{name}:8008/cluster", timeout=1).json()["members"]
            return [{"name": m["name"], "role": m["role"], "state": m["state"]} for m in members]
        except httpx.HTTPError:
            continue
    result = []
    for name in filter(None, os.getenv("KEYCLOAK_NODES", "").split(",")):
        try:
            ready = httpx.get(f"http://{name}:9000/auth/health/ready", timeout=1).is_success
        except httpx.HTTPError:
            ready = False
        result.append({"name": name, "role": "keycloak", "state": "running" if ready else "stopped"})
    return result


@app.get("/api/health")
def health():
    query("SELECT 1")
    return {"status": "ok"}
