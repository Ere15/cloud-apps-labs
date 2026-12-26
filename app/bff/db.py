"""Подключение к PostgreSQL и схема базы."""
import os
import time

import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

SCHEMA = """
CREATE TABLE IF NOT EXISTS tickets (
    id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    device     text NOT NULL,
    problem    text NOT NULL,
    status     text NOT NULL DEFAULT 'new',
    client     text NOT NULL,
    master     text,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS sessions (
    id            text PRIMARY KEY,
    username      text NOT NULL,
    roles         text[] NOT NULL,
    refresh_token text NOT NULL,
    expires_at    timestamptz NOT NULL
);
"""

# check: перед выдачей соединение проверяется, поэтому после смены лидера
# приложение не получает из пула соединения с умершим узлом.
pool = ConnectionPool(
    os.environ["DATABASE_URL"],
    min_size=1,
    max_size=10,
    timeout=5,
    kwargs={"row_factory": dict_row, "connect_timeout": 3},
    check=ConnectionPool.check_connection,
    open=False,
)


def query(sql, *params):
    """Выполняет запрос в отдельной транзакции и возвращает строки, если они есть."""
    with pool.connection() as conn:
        cursor = conn.execute(sql, params)
        return cursor.fetchall() if cursor.description else []


def create_schema():
    """Ждёт базу до двух минут: кластер Patroni поднимается не сразу."""
    for attempt in range(60):
        try:
            with psycopg.connect(os.environ["DATABASE_URL"], connect_timeout=3) as conn:
                conn.execute(SCHEMA)
            return
        except psycopg.OperationalError:
            if attempt == 59:
                raise
            time.sleep(2)
