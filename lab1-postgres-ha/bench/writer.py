"""Нагрузка для failover.py: 8 потоков пишут строки и запоминают подтверждённые.

Запускается внутри контейнера bff. Аргументы: номер прогона и длительность в секундах.
Печатает JSON: самый длинный перерыв в записи, число потерянных подтверждённых строк
и медиану времени фиксации.
"""
import json
import os
import statistics
import sys
import threading
import time

import psycopg

THREADS = 8
run, duration = sys.argv[1], float(sys.argv[2])
dsn = os.environ["DATABASE_URL"]
stop_at = time.monotonic() + duration
confirmed = []  # (время подтверждения, поток, номер строки)
delays = []  # сколько секунд ждали подтверждения


def write(thread):
    number, conn = 0, None
    while time.monotonic() < stop_at:
        number += 1  # номер не повторяется даже после ошибки, поэтому дублей нет
        try:
            if conn is None:
                conn = psycopg.connect(dsn, autocommit=True, connect_timeout=2)
            started = time.monotonic()
            conn.execute("INSERT INTO bench VALUES (%s, %s, %s)", (run, thread, number))
            delays.append(time.monotonic() - started)
            confirmed.append((time.monotonic(), thread, number))
        except psycopg.Error:
            if conn:
                conn.close()
            conn = None
            time.sleep(0.1)


with psycopg.connect(dsn, autocommit=True) as conn:
    conn.execute("CREATE TABLE IF NOT EXISTS bench (run text, thread int, number int)")

threads = [threading.Thread(target=write, args=(i,)) for i in range(THREADS)]
for thread in threads:
    thread.start()
for thread in threads:
    thread.join()

times = sorted(moment for moment, _, _ in confirmed)
pause = max(b - a for a, b in zip(times, times[1:]))
# Если запись так и не вернулась, перерыв длится до конца прогона.
pause = max(pause, stop_at - times[-1])
with psycopg.connect(dsn) as conn:
    saved = set(conn.execute("SELECT thread, number FROM bench WHERE run = %s", (run,)))
acknowledged = {(thread, number) for _, thread, number in confirmed}
print(json.dumps({
    "pause_s": round(pause, 1),
    "confirmed": len(acknowledged),
    "lost": len(acknowledged - saved),
    "commit_ms": round(statistics.median(delays) * 1000, 1),
}))
