# backend/ — API, ingestie, procesare, MCP

Citește: `docs/06-backend.md` (model de date, endpoint-uri, procesare). Pentru cifre: `docs/02-indicatori-si-prognoza.md`. Pentru senzori: `docs/08-senzori-hardware.md`. Pentru serverul MCP de la `/mcp`: `docs/13-mcp.md`. Pentru date personale: `docs/10-gdpr-app-store.md`.

- Python, FastAPI, SQLAlchemy cu Alembic, pytest, PostgreSQL cu PostGIS, Redis.
- Rulează pe portul 8000, public la `https://api.andreinita.com`. `DATABASE_URL` și `REDIS_URL` vin din `infra/compose.yaml`.
- `GET /health` verifică baza de date și Redis; este operațional, în afara contractului.
- `/mcp` cere antetul `Authorization: Bearer <MCP_TOKEN>`. Fără `MCP_TOKEN`, MCP rămâne oprit; fără token merge doar local, cu `uv run uvicorn` și `FESTFLOW_ENV=local`; prin Compose cere mereu tokenul. Uneltele stau în `festflow/mcp_server.py`, iar logica lor în `festflow/services/`. Numele, textele și schemele lor vin din `festflow/mcp_tools.json`, o copie a `contracts/mcp/tools.json`: când se schimbă contractul, copiază-l din nou.
- `/v1` cere același token (contractul are unul singur): fără `MCP_TOKEN`, toate apelurile primesc 401, iar pe laptop merg cu `FESTFLOW_ENV=local`.
- Rutele stau în `festflow/api/`, logica în `festflow/services/`, modelele din contract în `festflow/schemas.py`, tabelele în `festflow/models.py`.
- Schema bazei de date: `uv run alembic upgrade head`. După o schimbare în `models.py`: `uv run alembic revision --autogenerate -m "..."`, apoi citește migrarea generată.
- Datele demo (eveniment, zone, program, bilete): `uv run python -m festflow.seed`, de câte ori vrei; telefoanele și biletele înregistrate rămân. `festflow/seed_data/` ține copii din `map/` și `ios/`, fiindcă imaginea Docker vede doar `backend/`; când se schimbă originalul, copiază-l din nou.
- Testele: `uv run pytest`, din `backend/`. Pornesc singure un PostgreSQL cu PostGIS în Docker; fără Docker, pune în `TEST_POSTGRES_DSN` o bază goală, doar de test (`postgresql://...`).
- Specificația OpenAPI se exportă din cod și trebuie să corespundă cu `contracts/`; `tests/test_contract.py` compară fiecare operație.
- Vizitele nu au tabel: `festflow/services/visits.py` le derivă la fiecare citire din `location_events`, iar `figures.py` face din ele ocuparea, timpul petrecut și statisticile. Regulile sunt la începutul fișierului `visits.py`. Pragul de tăcere: `VISIT_SILENCE_MINUTES`, implicit 30.
- Ora de „acum” și mutarea momentelor `wall` pe ceasul evenimentului trec doar prin `festflow/services/clock.py`.
- Prognoza și sosirile (`/forecast`, `/arrivals`) stau în `festflow/services/forecast.py`: se calculează la citire din preferințe, vizite și evenimentele `approach`. Regulile, inclusiv cele pe care documentația le lasă deschise, sunt la începutul fișierului; factorul de scalare intră doar prin `_factors`. Inelele de distanță (`/approach-rings`) ies din același calcul (`_rings`), cu aceeași stare „pe drum”.
- Fluxul live (`festflow/services/live.py`) citește baza cel mult o dată pe secundă pentru toate panourile și trimite `sensors` la conectare, la fiecare citire nouă și când un senzor își schimbă starea. Marionetele, telefoanele virtuale și golirea serii sunt în `festflow/services/simulation.py`.
- Contoarele senzorilor și factorul de scalare stau în `festflow/services/sensors.py`: citirile se așază pe ceasul evenimentului la fiecare cerere, fără tabel de agregate. Seara unui senzor începe la sfârșitul serii dinainte, nu la 18:00. Un senzor tace după 60 de secunde reale fără citire primită (`received_at`); timpul cât simularea stă nu se numără. `last_5m` înseamnă 5 minute pe ceasul evenimentului pentru citirile `event` și 5 minute reale, după ora primirii, pentru citirile `wall` ale senzorului real.
- Orice cifră în oameni trece prin `estimates.estimate` sau `estimates.breakdown`, cu factorii din `sensors.scaling` (în `Snapshot.scaling` pentru seara în curs). Factorul numără ambele părți până la același moment și cere cel puțin 10 telefoane în eșantion; regulile sunt la începutul fișierului `sensors.py`. Cât `ticket` nu are reper, cele două publicuri iau același factor, din intrările în complex. O poartă care nu a trimis nimic în seara respectivă lasă grupul ei fără reper. Intrarea personalului (`access: staff`, după hartă, nu doar după coloană) nu intră în niciun reper. `GET /data-quality` din contract nu există încă (taskul 16); `ScalingFactor` este gata pentru el.
- Ingestia este idempotentă după UUID-ul evenimentului. `location_events` este doar adăugat, niciodată modificat.
- Uneltele MCP sunt învelișuri subțiri peste același strat de servicii ca REST; fără logică dublată.
- Doar agregate în ieșiri, cu pragul minim de 10 persoane. Dispozitivele virtuale sunt marcate și se pot filtra.
- O singură migrare deschisă la un moment dat.
- Vizitele, timpul petrecut, scalarea și prognoza sunt taskuri complexe (Fable).
