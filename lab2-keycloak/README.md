# Лаба 2. Авторизация через Keycloak

```mermaid
flowchart LR
  user([Браузер]) --> web[nginx + React]
  web -->|/api| bff[BFF, FastAPI]
  web -->|/auth| k1[keycloak1]
  web -->|/auth| k2[keycloak2]
  bff -->|обмен кода на токены| web
  bff --> db[(PostgreSQL)]
  k1 & k2 --> db
  k1 <-->|кэш Infinispan| k2
```

Рабочая версия: https://pcis.jimmyworm.duckdns.org

## Запуск

```sh
docker compose up -d --build
```

Первый запуск занимает одну-две минуты: первая реплика создаёт схему базы и загружает настройки из `keycloak/realm.json`, вторая её ждёт. Нужно около 2 ГБ памяти.

Приложение: http://localhost:8080

| Логин | Пароль | Что может |
|---|---|---|
| `client` | `client` | Создаёт заявки, видит только свои |
| `master` | `master` | Видит все заявки, меняет статус |
| `admin` | `admin` | Всё, включая удаление |

Консоль Keycloak: http://localhost:8080/auth/admin, логин и пароль `root`. Эти пароли годятся только для своего компьютера.

## Проверить отказ реплики

1. Войдите в приложение. В шапке видны обе реплики.
2. Остановите одну: `docker compose stop keycloak1`.
3. Обновите страницу через минуту. Access-токен уже истёк, BFF обновил его на второй реплике, и вы остались в системе.
4. Верните реплику: `docker compose start keycloak1`.

То же самое и проверку ролей делает скрипт `./check.py` (около 4 минут).

## Эксплуатация

```sh
docker compose ps                         # обе реплики должны быть healthy
docker compose logs -f keycloak1
docker compose exec db psql -U postgres keycloak -c 'select * from jgroups_ping'   # кто в кластере, после аварии могут остаться старые строки
docker compose exec -T db pg_dump -U postgres -Fc keycloak > keycloak.dump         # резервная копия
```

- **Новый пользователь:** консоль, realm `service`, Users. Роль `client`, `master` или `admin` назначается на вкладке Role mapping.
- **Смена настроек realm:** в консоли. Файл `realm.json` читается только при первом запуске.
- **Обновление Keycloak:** сделать копию базы, поменять версию в `keycloak/Dockerfile`, выполнить `docker compose up -d --build`.

| Проблема | Что делать |
|---|---|
| Invalid parameter: redirect_uri | Сайт открыт не по тому адресу. Он должен совпадать с `PUBLIC_URL` |
| 502 или долгая загрузка входа | Реплики ещё стартуют, смотрите `docker compose ps` |
| Вход сломался после смены `PUBLIC_URL` | Поправьте Valid redirect URIs клиента `service-bff` в консоли |

## Запуск на сервере

За прокси с HTTPS используется дополнение `docker-compose.prod.yml`. Оно не публикует порты, закрывает консоль Keycloak и требует все секреты в `.env`: `PUBLIC_URL`, `DB_PASSWORD`, `KEYCLOAK_ROOT_PASSWORD`, `OIDC_CLIENT_SECRET`, `CLIENT_PASSWORD`, `MASTER_PASSWORD`, `ADMIN_PASSWORD`.

```sh
docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build
```

## Измерение хэш-функций

```sh
./bench/hash.py        # около 6 минут, нужен Python 3
```

Скрипт на время останавливает вторую реплику и пишет результат в [bench/results.csv](bench/results.csv). Разбор есть в [реферате](docs/report.pdf).
