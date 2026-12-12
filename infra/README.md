# Serverul FestFlow (Mac mini M4, Arch Linux ARM cu Omarchy)

## Ce rulează

Totul pornește din `compose.yaml`, la pornirea Docker, cu `restart: unless-stopped`.

| Ce | Unde | Din ce |
| --- | --- | --- |
| Panourile web (Next.js) | `127.0.0.1:3000` | `web/`, cu `web/Dockerfile` |
| API (FastAPI), cu MCP la `/mcp` | `127.0.0.1:8000` | `backend/` |
| `migrate`: schema și datele demo, apoi se oprește | niciun port | aceeași imagine ca API-ul |
| Simulatorul, cu camera de control | `127.0.0.1:8765`, **niciodată direct în tunel**; din afară doar prin panou, la `/simulare`, cu PIN | `simulator/`, cu `simulator/Dockerfile` |
| PostgreSQL 17 cu PostGIS 3.6 | `127.0.0.1:5432` | imagine gata făcută |
| Redis 8.6 | `127.0.0.1:6379` | imagine gata făcută |
| Conectorul tunelului `festflow` | doar conexiuni de ieșire | serviciul de utilizator `cloudflared-festflow`, la pornirea sistemului |

Ordinea la `up`: PostgreSQL, apoi `migrate` (`alembic upgrade head`, apoi `python -m festflow.seed`), apoi API-ul, apoi simulatorul. Panoul nu așteaptă pe nimeni. Ambele comenzi din `migrate` se pot rula oricând din nou. O migrare picată oprește pornirea API-ului; niște date demo refuzate nu: API-ul pornește cu cele vechi, iar logul `migrate` spune „ATENȚIE: datele demo NU s-au actualizat”.

Tunelul are două rute, configurate în panoul Cloudflare (Networking → Tunnels → `festflow`):

| Adresă publică | Serviciu local |
| --- | --- |
| `festflow.andreinita.com` | `http://127.0.0.1:3000` |
| `api.andreinita.com` | `http://127.0.0.1:8000` |

Portul 8765 nu primește niciodată o rută: camera de control nu cere parolă, iar cine ajunge la ea conduce demo-ul. Din afară se ajunge la simulare doar prin panou, cu `CONTROL_PIN`.

Pe același server rulează și alte proiecte, cu tunelurile lor. **Nu reporni Mac mini-ul sau serviciul Docker.** Repornești doar containerele `festflow`, cu `docker compose`. Nu folosi `docker system prune` și nu opri alte servicii `cloudflared-*`.

## Acces la server

```bash
ssh -p 4444 andrei@andreinita.go.ro
```

Intrarea se face cu cheie SSH. Parola nu se scrie în repo, iar agenții nu fac deploy din proprie inițiativă, doar când le cere un om din echipă.

## Pornirea

Pe server, fișierele stau în `~/festflow`, iar comenzile se dau din `~/festflow/infra`. Pe un laptop, aceiași pași merg din directorul `infra/` al repo-ului, fără tunel.

```bash
cp .env.example .env   # apoi completează-l; fiecare variabilă este explicată acolo
docker compose up -d --build --wait
docker compose ps
```

Build-ul are nevoie de internet: pachetele npm și Python și fonturile panoului (Google Fonts, prin `next/font`) se descarcă atunci. Containerele pornite nu mai au nevoie. Pe Mac mini, un build de la zero durează în jur de un minut.

## Actualizarea

Din rădăcina repo-ului de pe laptop, cu `main` adus la zi:

```bash
rsync -a --delete \
  --exclude .env --exclude .venv --exclude node_modules --exclude .next --exclude __pycache__ \
  --exclude .pytest_cache --exclude .ruff_cache --exclude 'web/public/maplibre' \
  -e 'ssh -p 4444' backend infra web simulator map design .dockerignore andrei@andreinita.go.ro:festflow/
ssh -p 4444 andrei@andreinita.go.ro 'cd festflow/infra \
  && for s in api web simulator; do docker tag festflow-${s} festflow-${s}:anterior 2>/dev/null; done; \
  docker compose build && docker compose run --rm migrate && docker compose up -d --wait'
```

- `--delete` șterge de pe server fișierele șterse din repo, ca o migrare sau o pagină scoasă să nu intre în imagine. `.env` este exclus, deci rămâne.
- Cât timp se construiesc imaginile și rulează `migrate`, versiunea veche merge mai departe. Dacă migrarea pică, comanda se oprește acolo și nu schimbă niciun container.
- `up` recreează doar containerele a căror imagine sau configurare s-a schimbat. O actualizare doar a API-ului nu atinge simulatorul și nici seara care rulează în el: simulatorul ține evenimentele în coadă până răspunde API-ul din nou.
- `.env` nu se copiază. `MCP_TOKEN` lipsă oprește `docker compose` înainte să atingă ceva.

### Prima actualizare după trecerea la stack-ul complet

1. Pe server, adaugă în `~/festflow/infra/.env` `CONTROL_PIN=` cu un PIN (vezi `.env.example`) și verifică că există `MCP_TOKEN`.
2. Rulează o dată rsync cu `-n` în plus, ca să vezi ce ar șterge `--delete`, apoi comenzile de mai sus.
3. Se întâmplă o singură dată: containerul nginx al paginii provizorii este înlocuit de panou, iar PostgreSQL repornește o dată, cu datele intacte, pentru că s-a schimbat verificarea lui de sănătate.
4. Dacă baza nu avea deloc tabela `alembic_version` (tabele create altfel decât cu Alembic), `migrate` pică cu „already exists”; spune-i echipei de backend înainte să faci altceva.

### Verificarea

```bash
curl https://api.andreinita.com/health                                       # de oriunde
curl -o /dev/null -w '%{http_code}\n' https://api.andreinita.com/v1/clock     # 401: cere tokenul
curl -o /dev/null -w '%{http_code}\n' https://festflow.andreinita.com/live    # 200
docker compose ps                                                             # pe server: toate „healthy”, migrate „Exited (0)”
docker compose logs migrate                                                   # „Date demo încărcate: …”
```

Răspunsul bun de la `/health` este `{"status":"ok","database":"ok","redis":"ok"}`. Cod 503 înseamnă că baza de date sau Redis nu răspunde; 502, că API-ul sau panoul este oprit; 530, că tunelul nu este conectat.

Camera de control a simulatorului se deschide la `https://festflow.andreinita.com/simulare` și cere `CONTROL_PIN` din `.env`; de acolo se conduce seara pe care o văd toate paginile. Panoul îi trimite cererile sub calea `/public/`, pe care simulatorul o servește doar cu PIN-ul în cookie; fără `CONTROL_PIN`, din afară nu se deschide deloc. Fără PIN se ajunge doar de pe laptop, printr-un tunel SSH: `ssh -p 4444 -L 8765:127.0.0.1:8765 andrei@andreinita.go.ro`, apoi `http://127.0.0.1:8765`. Repornirea containerului `simulator` oprește seara în curs: după o actualizare care îl atinge, seara se pornește din nou din camera de control.

### Revenirea la versiunea anterioară

Comanda de actualizare păstrează imaginile de dinainte ca `festflow-<serviciu>:anterior`. Revenirea durează câteva secunde și nu rulează `migrate`, deci merge și după o migrare nouă, cât timp migrarea doar adaugă:

```bash
cd ~/festflow/infra
for s in api web simulator; do docker tag festflow-${s}:anterior festflow-${s}; done
docker compose up -d --no-build --no-deps --wait api web simulator
```

Următoarea actualizare reconstruiește din fișierele de pe server. Pentru a rămâne pe versiunea veche, fă pe laptop `git checkout <commit>` și repetă actualizarea; o migrare deja aplicată se desface doar cu `docker compose run --rm migrate alembic downgrade <revizie>`, rulat cu imaginea nouă.

## Seara simulată

Simulatorul pornește oprit, la 17:00, și nu atinge API-ul până nu apeși „Pornește” (sau un pas, sau „Repornește”). Atunci golește seara de pe API și o începe pe a lui. Motorul nu își păstrează starea pe disc, deci:

- O repornire a containerului `simulator` (un `up` cu cod nou în `simulator/`, o eroare) nu șterge nimic de pe API, dar seara din simulator se pierde. „Pornește” începe una nouă, de la 17:00.
- Dacă o actualizare schimbă `simulator/`, fă-o între două rulări ale demo-ului, nu în timpul uneia.

Dacă `migrate` scrie că datele demo nu s-au actualizat din cauza unei zone sau a unui senzor scos din hartă, golește seara (`POST /v1/simulation/reset`, sau „Repornește” în simulator), apoi `docker compose run --rm migrate`.

## Senzorul de la poarta personalului

Raspberry Pi-ul trimite citirile direct la API, prin tunel. Pe Pi, în `/etc/festflow-sensor.env` (`sudo nano /etc/festflow-sensor.env`, apoi `sudo systemctl restart festflow-sensor`; detalii în `sensors/README.md`):

```bash
FESTFLOW_API_URL=https://api.andreinita.com
FESTFLOW_TOKEN=<MCP_TOKEN din ~/festflow/infra/.env de pe server>
FESTFLOW_SENSOR_ID=senzor-poarta-personal
```

`senzor-poarta-personal` vine din harta din `map/`, încărcată de `migrate`; simulatorul nu trimite citiri pentru el. Verificare, pe server: `docker compose logs api | grep sensor-readings` arată cereri cu 200, iar `docker compose exec postgres psql -U festflow -d festflow -c "select count(*) from sensor_readings where sensor_id = 'senzor-poarta-personal'"` crește la fiecare trecere.

## Tunelul

1. Copiază `cloudflared/cloudflared-festflow.service` în `~/.config/systemd/user/` pe server, apoi rulează `systemctl --user daemon-reload` și `systemctl --user enable cloudflared-festflow`.
2. Rulează de pe laptop `cloudflared/install-token.sh -p <port> <user>@<server>` și lipește tokenul din panoul Cloudflare când îl cere.

Tokenul stă doar pe server, în `~/.config/cloudflared/festflow.token`. Dacă ajunge în altă parte, apasă „Rotate token” în panou și repetă pasul 2.

```bash
systemctl --user status cloudflared-festflow
journalctl --user -u cloudflared-festflow -n 50
```
