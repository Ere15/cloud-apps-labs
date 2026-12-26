#!/bin/sh
# Две базы на одном сервере: заявки и Keycloak, у каждой свой владелец.
set -e
psql -v ON_ERROR_STOP=1 -U postgres -v password="$DB_PASSWORD" <<'SQL'
CREATE ROLE app LOGIN PASSWORD :'password';
CREATE DATABASE app OWNER app;
CREATE ROLE keycloak LOGIN PASSWORD :'password';
CREATE DATABASE keycloak OWNER keycloak;
SQL
