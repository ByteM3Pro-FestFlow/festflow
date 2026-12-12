# Serverul FestFlow (Mac mini M4, Arch Linux ARM cu Omarchy)

## Ce rulează

| Ce | Unde | Cum pornește |
| --- | --- | --- |
| API (FastAPI, din `backend/`) | `127.0.0.1:8000` | `compose.yaml`, la pornirea Docker |
| Pagina web provizorie (nginx, din `web-placeholder/`) | `127.0.0.1:3000` | `compose.yaml`, la pornirea Docker |
| PostgreSQL 17 cu PostGIS 3.6 | `127.0.0.1:5432` | `compose.yaml`, la pornirea Docker |
| Redis 8.6 | `127.0.0.1:6379` | `compose.yaml`, la pornirea Docker |
| Conectorul tunelului `festflow` | doar conexiuni de ieșire | serviciul de utilizator `cloudflared-festflow`, la pornirea sistemului |

Tunelul are două rute, configurate în panoul Cloudflare (Networking → Tunnels → `festflow`):

| Adresă publică | Serviciu local |
| --- | --- |
| `festflow.andreinita.com` | `http://127.0.0.1:3000` |
| `api.andreinita.com` | `http://127.0.0.1:8000` |

Pe același server rulează și alte proiecte, cu tunelurile lor. **Nu reporni Mac mini-ul sau serviciul Docker.** Nu folosi `docker system prune` și nu opri alte servicii `cloudflared-*`.

## Acces la server

```bash
ssh -p 4444 andrei@andreinita.go.ro
```

Intrarea se face cu cheie SSH. Parola nu se scrie în repo, iar agenții nu fac deploy din proprie inițiativă, doar când le cere un om din echipă.

## Serviciile

Pe server, fișierele stau în `~/festflow/infra`. Pe un laptop, aceiași pași merg din directorul `infra/` al repo-ului, fără tunel.

```bash
cp .env.example .env   # apoi pune o parolă: openssl rand -hex 24, și un MCP_TOKEN: openssl rand -hex 32
docker compose up -d --wait
docker compose ps
```

Actualizarea serverului, din rădăcina repo-ului de pe laptop:

```bash
rsync -a --exclude .venv --exclude __pycache__ --exclude .pytest_cache --exclude .env -e 'ssh -p 4444' backend infra andrei@andreinita.go.ro:festflow/
ssh -p 4444 andrei@andreinita.go.ro 'cd festflow/infra && docker compose up -d --build --wait'
```

`.env` nu se copiază la actualizare. Dacă îi lipsește `MCP_TOKEN`, API-ul pornește, dar `/mcp` răspunde 404.

Verificarea, de oriunde:

```bash
curl https://api.andreinita.com/health
```

Răspunsul bun este `{"status":"ok","database":"ok","redis":"ok"}`. Cod 503 înseamnă că baza de date sau Redis nu răspunde; 502, că API-ul este oprit; 530, că tunelul nu este conectat.

Parola bazei de date contează doar la prima pornire, când se creează volumul. Dacă schimbi `.env` după aceea, schimb-o și în PostgreSQL.

## Tunelul

1. Copiază `cloudflared/cloudflared-festflow.service` în `~/.config/systemd/user/` pe server, apoi rulează `systemctl --user daemon-reload` și `systemctl --user enable cloudflared-festflow`.
2. Rulează de pe laptop `cloudflared/install-token.sh -p <port> <user>@<server>` și lipește tokenul din panoul Cloudflare când îl cere.

Tokenul stă doar pe server, în `~/.config/cloudflared/festflow.token`. Dacă ajunge în altă parte, apasă „Rotate token” în panou și repetă pasul 2.

```bash
systemctl --user status cloudflared-festflow
journalctl --user -u cloudflared-festflow -n 50
```
