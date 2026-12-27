# Лабораторные работы: проектирование серверных информационных систем

Одно приложение, заявки на ремонт в сервисный центр, показано в двух отказоустойчивых схемах.

| | Лаба 1 | Лаба 2 |
|---|---|---|
| Тема | Отказоустойчивость PostgreSQL | Авторизация средствами Keycloak |
| Отчёт | [PDF](lab1-postgres-ha/docs/report.pdf), [DOCX](lab1-postgres-ha/docs/report.docx) | [PDF](lab2-keycloak/docs/report.pdf), [DOCX](lab2-keycloak/docs/report.docx) |
| Стенд | 3 узла Patroni, 3 узла etcd, HAProxy | 2 реплики Keycloak, PostgreSQL |
| Инструкция | [lab1-postgres-ha](lab1-postgres-ha/README.md) | [lab2-keycloak](lab2-keycloak/README.md) |
| Опыт | Простой и потеря данных при отказах | Цена входа при разных хэш-функциях |

## Быстрый запуск

Нужен Docker с Compose 2.24 или новее. Оба стенда занимают порт 8080, поэтому запускаются по очереди.

```sh
cd lab1-postgres-ha          # или lab2-keycloak
docker compose up -d --build
```

Приложение откроется на http://localhost:8080. Остановить: `docker compose down`, вместе с данными: `docker compose down -v`.

## Что где лежит

- `app/bff` – сервер на FastAPI, один на обе лабы. Без `OIDC_ISSUER` вход отключён (лаба 1).
- `app/frontend` – интерфейс на React.
- `lab1-postgres-ha`, `lab2-keycloak` – настройки стендов, опыты и отчёты.
- `docs` – скрипт, который собирает отчёты из Markdown.
