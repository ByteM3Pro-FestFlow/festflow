"""Așteaptă ca simulatorul să termine seara și să-și livreze tot ce a produs.

Folosit de `e2e-smoke.sh`, rulat cu mediul simulatorului (`websockets` vine de acolo). Citește
mesajele `status` pe care camera de control le trimite la fiecare secundă (`server.py`): seara
s-a terminat când `clock.finished` este adevărat, iar livrarea s-a terminat când coada
publicatorului este goală (`publisher.queued == 0`; un lot iese din coadă doar după ce API-ul
l-a confirmat). Scrie ultimele cifre ale publicatorului în fișierul dat.

    python e2e_wait.py PORT FIȘIER TIMEOUT_SECUNDE

Ieșiri: 0 gata (loturile refuzate le judecă `e2e_compare.py`), 4 timpul a expirat, 5 camera de control nu răspunde.
"""

import json
import sys
import time

from websockets.exceptions import WebSocketException
from websockets.sync.client import connect


def main() -> int:
    port, out, budget = int(sys.argv[1]), sys.argv[2], float(sys.argv[3])
    deadline = time.monotonic() + budget
    shown = 0.0
    status: dict = {}
    try:
        with connect(f"ws://127.0.0.1:{port}/ws", open_timeout=10, max_size=None) as ws:
            while time.monotonic() < deadline:
                try:
                    raw = ws.recv(timeout=max(0.1, deadline - time.monotonic()))
                except TimeoutError:
                    break
                if isinstance(raw, bytes):
                    continue  # cadrele hărții
                message = json.loads(raw)
                if message.get("type") != "status":
                    continue
                status = message
                clock, publisher = message["clock"], message["publisher"]
                if time.monotonic() >= shown:
                    shown = time.monotonic() + 5
                    print(
                        f"  simulator: ora {clock['local']}, {clock['effective_speed']:g}×, "
                        f"trimise {publisher['sent_events']} evenimente, "
                        f"în coadă {publisher['queued']}",
                        flush=True,
                    )
                if clock["finished"] and publisher["queued"] == 0:
                    break
    except KeyboardInterrupt:
        return 130
    except (OSError, WebSocketException) as error:
        print(f"EROARE: camera de control nu răspunde: {error}", file=sys.stderr)
        return 5
    publisher = status.get("publisher", {})
    with open(out, "w", encoding="utf-8") as handle:
        json.dump(publisher, handle)
    if not (status.get("clock", {}).get("finished") and publisher.get("queued") == 0):
        local = status.get("clock", {}).get("local", "?")
        print(
            f"EROARE: simulatorul nu a terminat în {budget:g} s "
            f"(ora simulată {local}, în coadă {publisher.get('queued', '?')}, "
            f"ultima eroare a publicatorului: {publisher.get('last_error') or '-'})",
            file=sys.stderr,
        )
        return 4
    print(
        f"  simulator: seara s-a încheiat; livrate {publisher['sent_devices']} telefoane, "
        f"{publisher['sent_events']} evenimente, {publisher['sent_readings']} citiri de senzori; "
        f"refuzate {publisher['rejected']}, erori trecătoare {publisher['errors']}",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
