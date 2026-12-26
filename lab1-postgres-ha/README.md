# Лаба 1. Отказоустойчивость PostgreSQL

```mermaid
flowchart LR
  user([Браузер]) --> web[nginx + React] --> bff[BFF, FastAPI] --> haproxy[HAProxy]
  haproxy -->|только лидер| p1[(patroni1)]
  haproxy -.-> p2[(patroni2)]
  haproxy -.-> p3[(patroni3)]
  p1 -->|WAL| p2
  p1 -->|WAL| p3
  p1 & p2 & p3 <--> etcd[[etcd, 3 узла]]
```

## Запуск

```sh
docker compose up -d --build
```

Первый запуск занимает одну-две минуты: Patroni создаёт базу и копирует её на реплики.

- Приложение: http://localhost:8080
- Статистика HAProxy: http://localhost:7000

Нужно около 1 ГБ памяти. Пароли по умолчанию учебные, свои можно задать в `.env`: `POSTGRES_PASSWORD`, `REPLICATION_PASSWORD`, `APP_DB_PASSWORD`. Менять их нужно до первого запуска.

## Проверить отказ вручную

1. Создайте заявку в приложении. В шапке видно, какой узел лидер.
2. Убейте лидера, например `docker compose kill patroni1`.
3. Около 30 секунд приложение отвечает, что база переключается. Затем появится новый лидер, а заявка останется на месте.
4. Верните узел: `docker compose start patroni1`. Он сам станет репликой.

## Эксплуатация

```sh
docker compose exec patroni2 patronictl list                 # состояние кластера
docker compose exec patroni2 patronictl switchover           # плановая смена лидера
docker compose exec patroni2 patronictl edit-config          # настройки всего кластера
docker compose exec patroni2 patronictl pause                # отключить автоматику на время работ
docker compose exec patroni2 patronictl resume
docker compose exec patroni2 patronictl reinit tickets patroni1   # пересоздать сломанную реплику
docker compose exec etcd1 etcdctl endpoint status --cluster -w table
docker compose logs -f patroni1
```

Резервная копия с любого узла и восстановление на лидере (его имя показывает `patronictl list`):

```sh
docker compose exec -T patroni2 pg_dump -h /var/run/postgresql -U postgres -Fc app > app.dump
docker compose exec -T <лидер> pg_restore -h /var/run/postgresql -U postgres -d app --clean --if-exists < app.dump
```

| Проблема | Что делать |
|---|---|
| Приложение долго пишет «База переключается» | `patronictl list`: если лидера нет, проверьте, что живы хотя бы два узла etcd |
| Узел не возвращается в кластер | `docker compose logs <узел>`, затем `patronictl reinit tickets <узел>` |
| Порт 8080 занят | Поменяйте `127.0.0.1:8080:80` у сервиса `web` |

## Опыты

```sh
./bench/failover.py                              # все сценарии по 5 раз, около полутора часов
./bench/failover.py sync-kill-leader --runs 1    # один прогон
```

Нужен Python 3 на компьютере. Скрипт пишет в базу, убивает узлы и дописывает результат в [bench/results.csv](bench/results.csv). Разбор результатов есть в [реферате](docs/report.pdf).
