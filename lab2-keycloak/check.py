#!/usr/bin/env python3
"""Сквозная проверка лабы 2 на запущенном стенде: вход, роли, отказ реплики, выход."""
import html
import json
import re
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
from http.cookiejar import CookieJar, DefaultCookiePolicy
from pathlib import Path

URL = "http://localhost:8080"
HERE = Path(__file__).parent


class Browser:
    def __init__(self):
        # Как браузер: на localhost cookie с флагом Secure отправляются и по http.
        jar = CookieJar(DefaultCookiePolicy(secure_protocols=("http", "https")))
        self.http = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))

    def open(self, path, method="GET", body=None, form=None):
        """Возвращает (код ответа, текст)."""
        data = json.dumps(body).encode() if body else urllib.parse.urlencode(form).encode() if form else None
        request = urllib.request.Request(path if "://" in path else URL + path, data, method=method)
        if body:
            request.add_header("Content-Type", "application/json")
        try:
            with self.http.open(request, timeout=30) as response:
                return response.status, response.read().decode()
        except urllib.error.HTTPError as error:
            return error.code, error.read().decode()

    def login(self, name):
        _, page = self.open("/api/login")
        action = html.unescape(re.search(r'action="([^"]+)"', page).group(1))
        self.open(action, "POST", form={"username": name, "password": name})
        status, text = self.open("/api/me")
        assert status == 200, f"вход {name}: {status} {text}"
        assert json.loads(text)["username"] == name
        return self


def expect(name, got, want):
    print("ok  " if got == want else "FAIL", name)
    assert got == want, f"получено {got}, ожидалось {want}"


def compose(*args):
    subprocess.run(["docker", "compose", *args], cwd=HERE, check=True, capture_output=True)


expect("без входа доступа нет", Browser().open("/api/tickets")[0], 401)
expect("callback с чужим state отклонён", Browser().open("/api/callback?state=x&code=y")[0], 400)

client, master, admin = (Browser().login(name) for name in ("client", "master", "admin"))
status, text = client.open("/api/tickets", "POST", {"device": "Проверка", "problem": "Создано check.py"})
expect("клиент создаёт заявку", status, 201)
ticket = f"/api/tickets/{json.loads(text)['id']}"
expect("клиент не меняет статус", client.open(ticket, "PATCH", {"status": "done"})[0], 403)
expect("мастер меняет статус", master.open(ticket, "PATCH", {"status": "done"})[0], 200)
expect("мастер не создаёт заявки", master.open("/api/tickets", "POST", {"device": "aa", "problem": "bb"})[0], 403)
expect("мастер не удаляет заявки", master.open(ticket, "DELETE")[0], 403)

_, text = admin.open("/api/tickets", "POST", {"device": "Чужая", "problem": "Заявка администратора"})
foreign = json.loads(text)["id"]
expect("клиент не видит чужую заявку",
       foreign in [row["id"] for row in json.loads(client.open("/api/tickets")[1])], False)

for node in ("keycloak1", "keycloak2"):
    compose("kill", node)
    try:
        time.sleep(62)  # access-токен живёт 60 секунд: BFF обязан обновить его на второй реплике
        expect(f"{node} убит: старая сессия продолжает работать", client.open("/api/me")[0], 200)
        Browser().login("client")
        expect(f"{node} убит: новый вход работает", True, True)
    finally:
        compose("up", "-d", "--wait", node)

expect("администратор удаляет заявку", admin.open(ticket, "DELETE")[0], 204)
expect("администратор удаляет свою заявку", admin.open(f"/api/tickets/{foreign}", "DELETE")[0], 204)
expect("выход", client.open("/api/logout", "POST")[0], 204)
expect("после выхода доступа нет", client.open("/api/me")[0], 401)
_, page = client.open("/api/login")
expect("после выхода Keycloak снова просит пароль", 'type="password"' in page, True)
print("Всё работает")
