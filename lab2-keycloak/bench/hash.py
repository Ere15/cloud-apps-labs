#!/usr/bin/env python3
"""Сколько процессорного времени Keycloak тратит на один вход при разных хэш-функциях.

Стенд лабы 2 должен быть запущен. Нагружается одна реплика: вторая на время опыта останавливается.
Время процессора берётся из cgroup контейнера. Результат: results.csv.
"""
import csv
import json
import subprocess
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).parent
URL = "http://localhost:8080/auth"
THREADS, USERS, WARMUP, SECONDS, ROUNDS = 4, 8, 5, 10, 3
ALGORITHMS = ["argon2", "pbkdf2-sha512", "pbkdf2-sha256", "pbkdf2"]
SECRET = "bench-secret"


def compose(*args):
    return subprocess.run(["docker", "compose", *args], cwd=HERE.parent, check=True,
                          capture_output=True, text=True).stdout


def request(path, method="GET", body=None, form=None, token=None):
    data = json.dumps(body).encode() if body is not None else urllib.parse.urlencode(form).encode() if form else None
    call = urllib.request.Request(URL + path, data, method=method)
    if body is not None:
        call.add_header("Content-Type", "application/json")
    if token:
        call.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(call, timeout=60) as response:
        return response.read()


def admin_token():
    return json.loads(request("/realms/master/protocol/openid-connect/token", "POST", form={
        "grant_type": "password", "client_id": "admin-cli", "username": "root", "password": "root"}))["access_token"]


def create_realm(algorithm):
    request("/admin/realms", "POST", token=admin_token(), body={
        "realm": f"bench-{algorithm}",
        "enabled": True,
        "passwordPolicy": f"hashAlgorithm({algorithm})",
        "clients": [{"clientId": "bench", "secret": SECRET, "publicClient": False,
                     "directAccessGrantsEnabled": True, "serviceAccountsEnabled": True}],
        "users": [{"username": f"user{i}", "enabled": True, "email": f"user{i}@example.com",
                   "firstName": "a", "lastName": "b",
                   "credentials": [{"type": "password", "value": "bench-password"}]} for i in range(USERS)],
    })


def cpu_seconds():
    text = compose("exec", "-T", "keycloak1", "cat", "/sys/fs/cgroup/cpu.stat")
    return int(text.split("usage_usec ")[1].split()[0]) / 1e6


def load(realm, form, seconds):
    """Возвращает (запросов, секунд процессора на запрос, запросов в секунду)."""
    counts = [0] * THREADS
    stop_at = time.monotonic() + seconds

    def work(thread):
        while time.monotonic() < stop_at:
            user = {"username": f"user{(thread + counts[thread]) % USERS}"} if "password" in form else {}
            request(f"/realms/{realm}/protocol/openid-connect/token", "POST", form={**form, **user})
            counts[thread] += 1

    started, cpu = time.monotonic(), cpu_seconds()
    threads = [threading.Thread(target=work, args=(i,)) for i in range(THREADS)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    total = sum(counts)
    return total, (cpu_seconds() - cpu) / total, total / (time.monotonic() - started)


def main():
    client = {"client_id": "bench", "client_secret": SECRET}
    login = {**client, "grant_type": "password", "password": "bench-password"}
    # Запрос токена без пароля показывает цену всего остального, кроме хэша.
    cases = [("без пароля", "bench-argon2", {**client, "grant_type": "client_credentials"})]
    cases += [(name, f"bench-{name}", login) for name in ALGORITHMS]
    compose("stop", "keycloak2")
    rows = []
    try:
        for algorithm in ALGORITHMS:
            create_realm(algorithm)
        for _, realm, form in cases:  # прогрев JIT
            load(realm, form, WARMUP)
        for number in range(1, ROUNDS + 1):
            for name, realm, form in cases:
                total, cpu, rate = load(realm, form, SECONDS)
                rows.append({"case": name, "round": number, "requests": total,
                             "cpu_ms": round(cpu * 1000, 1), "per_second": round(rate, 1)})
                print(rows[-1], flush=True)
    finally:
        for algorithm in ALGORITHMS:
            try:
                request(f"/admin/realms/bench-{algorithm}", "DELETE", token=admin_token())
            except OSError as error:
                print(f"не удалён realm bench-{algorithm}: {error}")
        compose("up", "-d", "--wait", "keycloak2")
    with (HERE / "results.csv").open("w", newline="") as file:
        table = csv.DictWriter(file, rows[0])
        table.writeheader()
        table.writerows(rows)


if __name__ == "__main__":
    main()
