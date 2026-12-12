# backend/ — API, ingestie, procesare, MCP

Citește: `docs/06-backend.md` (model de date, endpoint-uri, procesare). Pentru cifre: `docs/02-indicatori-si-prognoza.md`. Pentru senzori: `docs/08-senzori-hardware.md`. Pentru serverul MCP de la `/mcp`: `docs/13-mcp.md`. Pentru date personale: `docs/10-gdpr-app-store.md`.

- Python, FastAPI, SQLAlchemy cu Alembic, pytest, PostgreSQL cu PostGIS, Redis.
- Rulează pe portul 8000, public la `https://api.andreinita.com`. `DATABASE_URL` și `REDIS_URL` vin din `infra/compose.yaml`.
- `GET /health` verifică baza de date și Redis; este operațional, în afara contractului.
- `/mcp` cere antetul `Authorization: Bearer <MCP_TOKEN>`. Fără `MCP_TOKEN`, MCP rămâne oprit; fără token merge doar local, cu `uv run uvicorn` și `FESTFLOW_ENV=local`; prin Compose cere mereu tokenul. Uneltele stau în `festflow/mcp_server.py`, iar logica lor în `festflow/services/`.
- `/v1` cere același token (contractul are unul singur): fără `MCP_TOKEN`, toate apelurile primesc 401, iar pe laptop merg cu `FESTFLOW_ENV=local`.
- Rutele stau în `festflow/api/`, logica în `festflow/services/`, modelele din contract în `festflow/schemas.py`, tabelele în `festflow/models.py`.
- Schema bazei de date: `uv run alembic upgrade head`. După o schimbare în `models.py`: `uv run alembic revision --autogenerate -m "..."`, apoi citește migrarea generată.
- Datele demo (eveniment, zone, program, bilete): `uv run python -m festflow.seed`, de câte ori vrei; telefoanele și biletele înregistrate rămân. `festflow/seed_data/` ține copii din `map/` și `ios/`, fiindcă imaginea Docker vede doar `backend/`; când se schimbă originalul, copiază-l din nou.
- Testele: `uv run pytest`, din `backend/`. Pornesc singure un PostgreSQL cu PostGIS în Docker; fără Docker, pune în `TEST_POSTGRES_DSN` o bază goală, doar de test (`postgresql://...`).
- Specificația OpenAPI se exportă din cod și trebuie să corespundă cu `contracts/`; `tests/test_contract.py` compară fiecare operație.
- Ingestia este idempotentă după UUID-ul evenimentului. `location_events` este doar adăugat, niciodată modificat.
- Uneltele MCP sunt învelișuri subțiri peste același strat de servicii ca REST; fără logică dublată.
- Doar agregate în ieșiri, cu pragul minim de 10 persoane. Dispozitivele virtuale sunt marcate și se pot filtra.
- O singură migrare deschisă la un moment dat.
- Vizitele, timpul petrecut, scalarea și prognoza sunt taskuri complexe (Fable).
