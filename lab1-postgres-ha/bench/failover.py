#!/usr/bin/env python3
"""Опыты с отказами кластера. Стенд должен быть запущен.

Запуск: ./failover.py [сценарий ...] [--runs N]. Результат дописывается в results.csv.
Длительность прогона нельзя сделать меньше: блокировка лидера истекает только через ttl.
"""
import argparse
import csv
import json
import subprocess
import time
from pathlib import Path

HERE = Path(__file__).parent
DEFAULT = {"ttl": 30, "loop_wait": 10, "retry_timeout": 10}
FAST = {"ttl": 20, "loop_wait": 5, "retry_timeout": 5}
DELAY_MS = 25  # задержка в одну сторону между узлами PostgreSQL в сценариях *-wan
CUT_S = 3  # за сколько секунд до отказа лидер теряет связь с репликами в сценариях *-cut
# сценарий: (синхронный режим, таймауты Patroni, что ломаем, секунд записи, сеть между узлами)
SCENARIOS = {
    "async-kill-leader": (False, DEFAULT, "leader", 60, "normal"),
    "sync-kill-leader": (True, DEFAULT, "leader", 60, "normal"),
    "async-kill-leader-wan": (False, DEFAULT, "leader", 60, "delay"),
    "sync-kill-leader-wan": (True, DEFAULT, "leader", 60, "delay"),
    "async-kill-leader-cut": (False, DEFAULT, "leader", 60, "cut"),
    "sync-kill-leader-cut": (True, DEFAULT, "leader", 60, "cut"),
    "async-kill-leader-ttl20": (False, FAST, "leader", 50, "normal"),
    "sync-kill-replica": (True, DEFAULT, "sync_standby", 35, "normal"),
    "sync-switchover": (True, DEFAULT, "switchover", 35, "normal"),
    # без отказа: только время фиксации
    "async-latency": (False, DEFAULT, None, 10, "normal"),
    "sync-latency": (True, DEFAULT, None, 10, "normal"),
    "async-latency-wan": (False, DEFAULT, None, 10, "delay"),
    "sync-latency-wan": (True, DEFAULT, None, 10, "delay"),
}
NODES = ("patroni1", "patroni2", "patroni3")


def compose(*args, check=True):
    return subprocess.run(["docker", "compose", *args], cwd=HERE.parent, check=check,
                          capture_output=True, text=True).stdout


def members():
    for node in NODES:
        output = compose("exec", "-T", node, "patronictl", "list", "-f", "json", check=False)
        if output.strip():
            return {row["Member"]: row for row in json.loads(output)}
    return {}


def find(role):
    return next((name for name, row in members().items()
                 if row["Role"].lower().replace(" ", "_") == role), None)


def wait_healthy(sync):
    """Ждёт лидера и две реплики, которые получают WAL в нужном режиме."""
    want = ["leader", "replica", "sync_standby"] if sync else ["leader", "replica", "replica"]
    for attempt in range(90):
        rows = members()
        roles = sorted(row["Role"].lower().replace(" ", "_") for row in rows.values())
        broken = [name for name, row in rows.items() if row["State"] not in ("running", "streaming")]
        if roles == want and not broken:
            return
        if attempt == 30 and broken and "leader" in roles:
            # Нужный WAL уже удалён на лидере, архива на стенде нет: копируем реплику заново.
            print("reinit:", *broken, flush=True)
            compose("exec", "-T", find("leader"), "patronictl", "reinit", "tickets", *broken, "--force")
        time.sleep(1)
    raise SystemExit("Кластер не восстановился: docker compose logs patroni1")


def configure(sync, timeouts):
    settings = [f"synchronous_mode={str(sync).lower()}"] + [f"{k}={v}" for k, v in timeouts.items()]
    options = [part for setting in settings for part in ("-s", setting)]
    compose("exec", "-T", "patroni1", "patronictl", "edit-config", "--force", *options)
    wait_healthy(sync)


def set_network(mode, nodes=NODES):
    """Замедляет (delay) или обрывает (cut) исходящий трафик nodes к другим узлам PostgreSQL.

    HAProxy и etcd это не затрагивает, normal возвращает обычную сеть.
    """
    effect = {"delay": f"delay {DELAY_MS}ms", "cut": "loss 100%"}.get(mode)
    containers = {node: compose("ps", "-q", node).strip() for node in NODES}
    containers = {node: box for node, box in containers.items() if box}  # убитый узел пропускаем
    addresses = {node: subprocess.run(
        ["docker", "inspect", "-f", "{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}", box],
        check=True, capture_output=True, text=True).stdout.strip() for node, box in containers.items()}
    for node in nodes:
        commands = ["tc qdisc del dev eth0 root 2>/dev/null || true"]
        if effect:
            commands += ["tc qdisc add dev eth0 root handle 1: prio",
                         f"tc qdisc add dev eth0 parent 1:3 netem {effect}"]
            commands += [f"tc filter add dev eth0 parent 1: protocol ip u32 match ip dst {address}/32 flowid 1:3"
                         for other, address in addresses.items() if other != node]
        subprocess.run(["docker", "run", "--rm", "-u", "root", "--cap-add", "NET_ADMIN",
                        "--network", f"container:{containers[node]}", "--entrypoint", "sh", "lab1-patroni",
                        "-ec", "\n".join(commands)], check=True)


def run_once(name, number):
    sync, _, target, duration, network = SCENARIOS[name]
    set_network("normal" if network == "cut" else network)  # после перезапуска узла настройки сети сбрасываются, поэтому каждый раз
    writer = subprocess.Popen(
        ["docker", "compose", "exec", "-T", "bff", "python", "/bench/writer.py",
         f"{name}-{number}-{int(time.time())}", str(duration)],
        cwd=HERE.parent, stdout=subprocess.PIPE, text=True)
    victim = None
    if target:
        time.sleep(8)
    if target == "switchover":
        compose("exec", "-T", "patroni1", "patronictl", "switchover", "--force")
    elif target:
        victim = find(target)
        if network == "cut":
            set_network("cut", [victim])
            time.sleep(CUT_S)
        compose("kill", "-s", "SIGKILL", victim)
    output, _ = writer.communicate()
    if victim:
        compose("start", victim)
    wait_healthy(sync)
    return {"scenario": name, "run": number, **json.loads(output)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scenarios", nargs="*", default=list(SCENARIOS), metavar="сценарий")
    parser.add_argument("--runs", type=int, default=5)
    args = parser.parse_args()
    for name in args.scenarios:
        if name not in SCENARIOS:
            parser.error(f"нет сценария {name}, есть: {', '.join(SCENARIOS)}")
    path = HERE / "results.csv"
    for name in args.scenarios:
        configure(*SCENARIOS[name][:2])
        for number in range(1, args.runs + 1):
            row = run_once(name, number)
            print(row, flush=True)
            new = not path.exists()
            with path.open("a", newline="") as file:
                table = csv.DictWriter(file, row)
                if new:
                    table.writeheader()
                table.writerow(row)
    set_network("normal")
    configure(True, DEFAULT)


if __name__ == "__main__":
    main()
