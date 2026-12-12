"""Linia de stare de la sfârșitul lui deploy.sh: radarul, laserul și trimiterea la server.

deploy.sh o rulează pe Pi imediat după repornirea serviciului:
    python3 deploy_status.py [URL]        implicit http://127.0.0.1:8080/data
Iese cu 3 dacă serviciul nu răspunde deloc; atunci deploy.sh arată jurnalul.
"""
from __future__ import annotations

import http.client
import json
import sys
import time
import urllib.request

URL = "http://127.0.0.1:8080/data"
START_TRIES = 20      # serviciul are atâtea încercări, la o secundă, să pornească
NO_ANSWER = 3         # codul de ieșire când serviciul nu răspunde
UPLINK_WAIT_S = 15    # primul lot pleacă după ~5–6 s; până atunci nu știm dacă serverul îl primește


def fetch(url: str) -> dict | None:
    try:
        with urllib.request.urlopen(url, timeout=2) as response:
            data = json.load(response)
    except (OSError, ValueError, http.client.HTTPException):   # și un răspuns tăiat la mijloc
        return None
    return data if isinstance(data, dict) else None


def line(d: dict) -> str:
    yes = lambda ok: 'da' if ok else 'NU'
    up = d.get('uplink')
    if up is None:
        server = 'nu e configurat'
    elif up['ok'] is None:
        server = 'încă nimic trimis'
    else:
        server = 'da' if up['ok'] else 'NU, ' + up['error']
    return ' '.join(str(x) for x in (
        'Mod:', d['cfg']['mode'], '| Radar:', yes(d['radar']['ok']), d['radar']['fps'], 'cadre/s',
        '| Laser:', yes(d['laser']['ok']), '| Server:', server))


def main(url: str = URL, fetch=fetch, sleep=time.sleep, now=time.monotonic) -> int:
    d = None
    for attempt in range(START_TRIES):
        d = fetch(url)
        if d is not None:
            break
        if attempt < START_TRIES - 1:
            sleep(1)
    if d is None:
        return NO_ANSWER
    # Imediat după pornire nu s-a trimis încă nimic: așteptăm primul răspuns al serverului.
    deadline = now() + UPLINK_WAIT_S
    while d.get('uplink') is not None and d['uplink'].get('ok') is None and now() < deadline:
        sleep(1)
        d = fetch(url) or d
    print(line(d), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:2]))
