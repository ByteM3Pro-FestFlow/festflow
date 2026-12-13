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

Pe server, fișierele stau în `~/festflow`, iar comenzile se dau din `~/festflow/infra`. Pe laptop, ca rezervă la demo, nu urma pașii de aici: folosește [„Rezerva locală”](#rezerva-locală), cu `infra/local.sh`.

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
- `.env` nu se copiază. `MCP_TOKEN` lipsă oprește `docker compose` înainte să atingă ceva. Altfel n-ar avea rost să pornească: același token apără `/mcp` și tot `/v1`, deci fără el API-ul ar răspunde 401 și panoului, și simulatorului, și telefoanelor.

### Prima actualizare după trecerea la stack-ul complet

1. Pe server, adaugă în `~/festflow/infra/.env` `CONTROL_PIN=` cu un PIN de 10 cifre sau mai lung (comanda e în `.env.example`) și verifică că există `MCP_TOKEN`. Un PIN scurt nu ajunge: același PIN apără și comenzile către agent din panou, iar nimic nu limitează numărul de încercări.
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

- O repornire a containerului `simulator` (un `up` cu cod nou în `simulator/` sau cu alte variabile pentru el, o eroare) nu șterge nimic de pe API, dar seara din simulator se pierde. „Pornește” începe una nouă, de la 17:00.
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

## Rezerva locală

Dacă la prezentare cade internetul sau tunelul, tot demo-ul pornește pe laptopul de prezentare: panoul, API-ul, simulatorul, baza de date și Redis. Fără tunel, fără Mac mini; serverul nu se atinge. `infra/local.sh` pune `compose.local.yaml` peste `compose.yaml` și atinge doar proiectul Compose `festflow`.

Față de server, rezerva schimbă două lucruri: API-ul ascultă pe toate interfețele (portul 8000), ca să ajungă la el iPhone-urile din aceeași rețea, și `CONTROL_PIN` devine obligatoriu. Celelalte porturi rămân pe `127.0.0.1`.

**Riscul portului deschis:** `/v1` și `/mcp` cer tokenul, dar pe `http` simplu tokenul trece necriptat, deci oricine ascultă pe un Wi-Fi deschis sau comun îl poate citi. `/health`, `/`, `/docs` și `/openapi.json` răspund oricui din rețea, fără token, dar nu conțin date ale serii. Folosește o rețea pe care o controlezi (hotspotul unui telefon al echipei).

### Înainte de prezentare, cu internet

1. **Docker Desktop instalat și deschis**, cu „Engine running”. Scriptul nu îl pornește singur: dacă Docker nu răspunde, se oprește și spune asta. Docker Compose trebuie să fie 2.24.4 sau mai nou, pentru `!override` din `compose.local.yaml`: verifică cu `docker compose version`; scriptul se oprește pe unul mai vechi.
2. **Repo-ul pe `main`, adus la zi:** `git switch main && git pull`.
3. **Prima construire, cu internet:** `infra/local.sh porneste`. Build-ul descarcă imaginile de bază, pachetele npm și Python și fonturile panoului. **Prima construire nu se poate face fără internet**, deci se face înainte de prezentare și se reia după fiecare `git pull`.
4. **O probă:** `infra/local.sh stare`, deschide `http://localhost:3000`, apoi `infra/local.sh opreste`.

La prima rulare, scriptul creează `infra/.env` din `.env.example`, cu `POSTGRES_PASSWORD`, `MCP_TOKEN` și `CONTROL_PIN` aleatoare și drepturi 600. Nu afișează valorile. Un `infra/.env` care există deja nu se rescrie niciodată.

### La demo

Din rădăcina repo-ului: `infra/local.sh porneste`; din alt director, cu calea întreagă spre fișier.

```bash
infra/local.sh porneste   # construiește, pornește și așteaptă să fie totul sănătos
infra/local.sh stare      # containerele și răspunsul de la /health
infra/local.sh opreste    # oprește containerele; baza de date și Redis rămân pe volume
```

Dacă build-ul pică (de exemplu fără internet) și imaginile au fost construite o dată, scriptul scrie „ATENȚIE” și pornește cu ele; avertismentul, cu data fiecărei imagini, se repetă la final. Dacă nu au fost construite niciodată, se oprește: atunci rezerva nu se poate porni.

Scriptul lucrează doar cu Docker-ul de pe laptop: dacă `DOCKER_HOST` sau contextul Docker curent duc în altă parte (de exemplu la server), se oprește fără să atingă nimic. Un `infra/.env` căruia îi lipsește `POSTGRES_PASSWORD`, `MCP_TOKEN` sau `CONTROL_PIN` nu se completează singur: scriptul spune ce linie trebuie adăugată.

La final, `porneste` scrie adresele și cât a durat:

| Ce | Adresă |
| --- | --- |
| Panoul | `http://localhost:3000` |
| Starea API-ului | `http://localhost:8000/health`, bine: `{"status":"ok","database":"ok","redis":"ok"}` |
| Camera de control | `http://localhost:3000/simulare` |
| API-ul pentru iPhone-uri | `http://<nume-mac>.local:8000`, cu numele scris de script (din `scutil --get LocalHostName`) |

`CONTROL_PIN` și `MCP_TOKEN` se citesc din `infra/.env`; scriptul spune unde e fișierul, nu valorile. După o schimbare în `infra/.env`, rulează din nou `infra/local.sh porneste`: Compose recreează doar containerele atinse. O valoare exportată în shell (de exemplu `ANTHROPIC_API_KEY`) are prioritate față de `infra/.env`.

### Panoul

Panoul din Compose nu are nevoie de `web/.env.local`: primește `API_URL=http://api:8000` și `API_TOKEN` din `infra/.env`.

Doar dacă pornești panoul separat, cu `npm run dev` în `web/`, peste API-ul local, pune în `web/.env.local`:

```bash
API_URL=http://127.0.0.1:8000
API_TOKEN=<MCP_TOKEN din infra/.env>
```

Portul 3000 este luat de panoul din Compose; oprește-l întâi: `docker compose -p festflow -f compose.yaml -f compose.local.yaml stop web`, din `infra/`. `SIM_URL` are implicit `ws://127.0.0.1:8765/ws`, simulatorul local, deci nu trebuie pus.

### Simulatorul

Rulează în Compose și este deja legat la API-ul local, cu tokenul din `infra/.env`. Pornește oprit, la 17:00: seara începe abia la „Pornește” (vezi [„Seara simulată”](#seara-simulată)).

Camera de control se deschide la `http://localhost:3000/simulare` și cere PIN-ul operatorului: `CONTROL_PIN` din `infra/.env`, 10 cifre generate de script. Direct, fără PIN, se deschide și la `http://127.0.0.1:8765`, doar de pe laptop.

### iPhone-urile

1. **Aceeași rețea** (neîncercat pe telefoane): hotspotul unui telefon, cu laptopul și celelalte telefoane conectate la el, sau un Wi-Fi fără izolarea clienților. Izolarea clienților, des pornită pe rețelele de oaspeți, blochează și numele `.local`, și portul 8000. Hotspotul laptopului nu ajută când cade internetul: macOS partajează doar o altă conexiune. Dacă firewall-ul macOS este pornit, permite conexiunile de intrare pentru Docker.
2. **Proba din telefon:** în Safari, `http://<nume-mac>.local:8000/health` trebuie să arate același răspuns ca pe laptop. Dacă numele `.local` nu se găsește, folosește IP-ul laptopului, din `ipconfig getifaddr en0`: `http://<IP>:8000` (neîncercat pe telefoane).
3. **Aplicația, construită pentru API-ul local:** în `ios/`, copiază `Config/Local.xcconfig.example` ca `Config/Local.xcconfig` (dacă nu există deja) și pune în el:

   ```
   API_BASE_URL = http:/$()/<nume-mac>.local:8000
   API_TOKEN = <MCP_TOKEN din infra/.env>
   ```

   Cu IP în loc de nume: `API_BASE_URL = http:/$()/<IP>:8000`. `$()` rămâne așa: desparte cele două bare, altfel xcconfig le citește ca început de comentariu. Apoi construiește și instalează din nou aplicația pe fiecare telefon, ca în `ios/README.md`, „Instalarea pe un iPhone”. Tokenul și adresa intră în aplicație la build, deci telefoanele construite pentru server nu merg pe rezervă fără o nouă instalare. Puntea `scripts/demo-iphones.py` citește același `Config/Local.xcconfig`, deci vorbește și ea cu API-ul local.
4. **`http` simplu spre `.local`:** aplicația `FestFlow` îl are permis deja (`NSAllowsLocalNetworking` în `ios/project.yml`). La prima legătură, iOS cere acordul pentru rețeaua locală: apasă „Permite”. Dacă a fost refuzat: Setări, Aplicații, FestFlow, Rețea locală. „FestFlow Demo” nu folosește serverul deloc.
5. **După demo:** pune la loc adresa și tokenul serverului în `Config/Local.xcconfig` și instalează din nou.

### Senzorul real de la poartă

Pi-ul trimite la adresa publică, deci în rezervă nu apare nimic de la el până nu e îndreptat spre laptop. În `/etc/festflow-sensor.env` de pe Pi (vezi [„Senzorul de la poarta personalului”](#senzorul-de-la-poarta-personalului)): `FESTFLOW_API_URL=http://<nume-mac>.local:8000` și `FESTFLOW_TOKEN=<MCP_TOKEN din infra/.env de pe laptop>`, apoi `sudo systemctl restart festflow-sensor`. După demo, pune la loc valorile serverului. Neîncercat.

### MCP

Partea cu MCP din demo nu merge în rezervă: claude.ai are nevoie de adresa publică HTTPS, pe care laptopul nu o are, iar `transport_security()` din `backend/festflow/mcp_server.py` acceptă doar numele `127.0.0.1`, `localhost`, `[::1]`, `api.andreinita.com` și `api`, nu `<nume-mac>.local`.

### Agentul de operațiuni

Codul din backend care citește `AGENT_ENABLED` și `ANTHROPIC_API_KEY` este în `main`, iar Compose îi trece variabilele. Secțiunea „Agent” din panou apare doar cu `AGENT_UI=1`. Agentul din rezervă pornește cu `AGENT_ENABLED=1` și `ANTHROPIC_API_KEY` în `infra/.env` (cheia doar acolo, niciodată în repo), plus `AGENT_UI=1` pentru secțiunea din `/admin`; celelalte setări ale lui au valori implicite. Fără cheie, `AGENT_SCRIPTED=1` îl face să hotărască după reguli fixe, pentru un demo fără model. Consumul din creditul API-ului se reglează din `infra/.env` cu `AGENT_HEARTBEAT_SECONDS` (verificarea periodică, implicit 600) și `AGENT_MIN_GAP_SECONDS` (pauza minimă dintre apelurile pornite de o problemă, implicit 60), amândouă în secunde pe ceasul evenimentului: valori mai mari înseamnă mai puține apeluri. După planul din `docs/13-mcp.md`, cu internet rulează ca pe server, iar fără internet nu ajunge la model și apare „în pauză”, cu dispecerul, simulatorul și panoul mergând mai departe. Pornirea agentului în rezerva locală nu a fost încă încercată.

Publicul de pe drum pe intrări (blocul „Spre intrări” și sosirile pe poartă din cardurile porților) apare doar cu `APPROACH_ZONES_ENABLED=1` în `infra/.env`; Compose trece variabila API-ului. Gol înseamnă oprit, cu răspunsurile de dinainte. Se pornește cu API-ul și simulatorul din același `main`, după `migrate`.

Secțiunea „Agent” și agentul au nevoie de trei comutatoare împreună, în `infra/.env`, la fel pe server și în rezervă: `FESTFLOW_OPERATIONS=1` pentru simulator (trimite tabloul operațional și aplică comenzile din coadă), `AGENT_ENABLED=1` cu `ANTHROPIC_API_KEY` pentru backend și `AGENT_UI=1` pentru panou. Fără cheie, `AGENT_SCRIPTED=1` lângă `AGENT_ENABLED=1` pune reguli fixe în locul modelului: deciziile poartă `model: scripted`, iar la demo se spune că nu este modelul. Rezerva nu pornește singură tabloul: `infra/local.sh` lasă `FESTFLOW_OPERATIONS` gol. O schimbare a lui `FESTFLOW_OPERATIONS` recreează containerul `simulator`, deci oprește seara în curs (vezi [„Seara simulată”](#seara-simulată)).

### Ce nu s-a măsurat încă

- **Timpul pornirii pe laptopul de demo:** _de măsurat de un om, cu imaginile deja construite: `infra/local.sh porneste` scrie la final „pornit în … s”. Timp măsurat: ______ (data, laptopul)._
- Un iPhone din aceeași rețea care apare pe `/live` al panoului local.
