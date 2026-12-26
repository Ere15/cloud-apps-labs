#!/bin/sh
# Patroni вызывает скрипт один раз, на первом лидере, и передаёт строку подключения.
set -e
psql "$1" -v ON_ERROR_STOP=1 -v password="$APP_DB_PASSWORD" <<'SQL'
CREATE ROLE app LOGIN PASSWORD :'password';
CREATE DATABASE app OWNER app;
SQL
