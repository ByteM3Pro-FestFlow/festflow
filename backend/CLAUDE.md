# backend/ — API, ingestie, procesare, MCP

Citește: `docs/06-backend.md` (model de date, endpoint-uri, procesare). Pentru cifre: `docs/02-indicatori-si-prognoza.md`. Pentru senzori: `docs/08-senzori-hardware.md`. Pentru serverul MCP de la `/mcp`: `docs/13-mcp.md`. Pentru date personale: `docs/10-gdpr-app-store.md`.

- Python, FastAPI, SQLAlchemy cu Alembic, pytest, PostgreSQL cu PostGIS, Redis.
- Specificația OpenAPI se exportă din cod și trebuie să corespundă cu `contracts/`.
- Ingestia este idempotentă după UUID-ul evenimentului. `location_events` este doar adăugat, niciodată modificat.
- Uneltele MCP sunt învelișuri subțiri peste același strat de servicii ca REST; fără logică dublată.
- Doar agregate în ieșiri, cu pragul minim de 10 persoane. Dispozitivele virtuale sunt marcate și se pot filtra.
- O singură migrare deschisă la un moment dat.
- Vizitele, timpul petrecut, scalarea și prognoza sunt taskuri complexe (Fable).
