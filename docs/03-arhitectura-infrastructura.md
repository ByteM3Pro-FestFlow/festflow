# Arhitectură și stack tehnic

Trei surse scriu date: telefoanele reale, telefoanele virtuale și senzorii de la intrări. Un singur API le primește, un proces le agregă, iar panourile și Claude citesc aceleași valori agregate.

&#91;embedded content: arhitectură · 3 surse, un API, 3 interfețe, 3 componente de date\]

Simulatorul intră prin aceeași ingestie ca telefoanele reale, iar senzorii printr-o ingestie separată. Panourile și serverul MCP citesc aceleași agregate, deci arată aceleași cifre.

## Stack tehnic

| Componentă | Tehnologii | De ce |
| --- | --- | --- |
| Aplicație iOS | Swift, SwiftUI, SwiftData, Core Location, MapKit, VisionKit; logica în pachete Swift separate (`LocationCore`, `SyncQueue`, `APIClient`); proiect generat cu XcodeGen sau Tuist | Control complet asupra localizării în fundal; module testabile fără interfață; fără conflicte de merge în proiectul Xcode |
| Simulator de flotă | La semifinală, Python, în Docker, cu același format de evenimente ca telefoanele (`simulator/`); după, un program Swift de linie de comandă care folosește același `LocationCore` ca aplicația | Telefoanele virtuale execută exact logica de pe iPhone, nu o copie rescrisă |
| Contracte | OpenAPI pentru API, JSON Schema pentru evenimentele de locație și pentru citirile senzorilor; clienți generați cu `swift-openapi-generator` și `openapi-typescript` | O singură sursă de adevăr între iOS, simulator, backend și web |
| Backend | Python, FastAPI, SQLAlchemy cu Alembic, pytest; SDK-ul oficial MCP pentru Python | Rapid de scris și de testat; specificația OpenAPI se exportă din cod și se compară în CI cu cea din `contracts/` |
| Date | PostgreSQL cu PostGIS; Redis | Interogări geografice direct în baza de date; stare live rapidă |
| Procesare | Un worker Python cu joburi periodice | Suficient pentru demo; se înlocuiește cu o coadă de mesaje la volum mare |
| Panouri web | Next.js cu TypeScript, Tailwind CSS, shadcn/ui și componente Watermelon UI, MapLibre GL pentru hartă, Playwright pentru teste | Un singur proiect pentru partea de staff și cea de admin |
| Senzori | Un mic serviciu-punte care traduce ce trimite senzorul într-un format comun | Tipul senzorului se poate schimba fără să atingem restul sistemului |
| Infrastructură | Docker Compose pe Mac mini M4 cu Omarchy Linux, imagini arm64, tunel HTTPS public (de exemplu Cloudflare Tunnel), GitHub Actions | Totul pornește cu o comandă; telefoanele și Claude ajung la server de oriunde |
| Build iOS | Xcode pe un Mac cu macOS; runner macOS găzduit pentru CI; instalare directă sau TestFlight | Xcode nu rulează pe Linux, deci Mac mini-ul cu Omarchy nu poate compila aplicația |
| Fișiere și monitorizare | Stocare compatibilă S3 pentru galerii; Sentry și loguri structurate | Imaginile nu stau în baza de date; erorile se văd imediat |

Structura repo-ului: `ios/`, `backend/`, `web/`, `contracts/`, `simulator/`, `infra/`. Versiunile exacte se fixează în faza 0, la ultimele stabile din acel moment.

## Găzduire și porturi

Nu trebuie deschis niciun port de intrare pe router. Tunelul Cloudflare face doar conexiuni de ieșire de pe Mac mini, pe portul 7844 ([documentația Cloudflare](https://developers.cloudflare.com/tunnel/configuration)), iar serviciile ascultă doar local.

| Serviciu | Port local | Expus public |
| --- | --- | --- |
| Panouri web (Next.js) | 3000 | Da, prin tunel, la `festflow.andreinita.com` |
| API, ingestie și MCP (FastAPI) | 8000 | Da, prin tunel, la `api.andreinita.com`, cu MCP la `api.andreinita.com/mcp` |
| PostgreSQL cu PostGIS | 5432 | Nu |
| Redis | 6379 | Nu |
| Stocare imagini | 9000 | Nu; imaginile se servesc prin API |
| Simulator, cu camera de control | 8765 | Nu, niciodată: cine ajunge la el conduce demo-ul. Vorbește cu API-ul în rețeaua Docker, iar panoul îl conduce prin `ws://simulator:8765/ws` |
| Punte senzori | Niciunul de intrare | Nu; trimite citirile la `api.andreinita.com` |
| SSH | 4444 | Rămâne cum este azi |

Tot sistemul pornește cu `docker compose up` din `infra/`: PostgreSQL, Redis, migrarea cu datele demo, API-ul, simulatorul și panoul. Pașii și comenzile sunt în `infra/README.md`. Ce e nevoie de la tine când începe implementarea:

- [x] Domeniul `andreinita.com` adăugat în contul tău Cloudflare, cu DNS-ul administrat acolo
- [x] Un tunel cu două rute: `festflow.andreinita.com` spre portul 3000 și `api.andreinita.com` spre portul 8000
- [x] Tokenul tunelului pus pe Mac mini ca secret, nu în repo
- [x] Docker și Docker Compose pe Mac mini, cu ieșire permisă pe porturile 443 și 7844
- [ ] O cheie SSH dedicată pentru deploy
