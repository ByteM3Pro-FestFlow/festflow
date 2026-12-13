# web/ — panourile de staff și admin

Citește: `docs/07-panouri-web-design.md`. Pentru ce înseamnă cifrele: `docs/02-indicatori-si-prognoza.md`. Pentru marionetă și controlul simulatorului: `docs/09-simulator-harta-demo.md`.

- Next.js cu TypeScript, Tailwind CSS, shadcn/ui, piese din Watermelon UI, MapLibre GL, Playwright.
- Culorile, razele și mărimile de text vin din `design/tokens.json` (vezi `design/README.md`); `globals.css` doar le dă numele folosite de componente. Nu scrie o culoare direct într-o componentă.
- Componentele de bază se instalează o dată; taskurile doar le compun.
- Panourile rulează pe portul 3000 și sunt publice la `https://festflow.andreinita.com`. Browserul nu apelează direct API-ul, ca să nu ajungă tokenul în el: citește `/api/server` și `/api/server/live`, iar serverul Next.js cere datele de la `API_URL` (implicit `https://api.andreinita.com`; în Docker `http://api:8000`) cu `API_TOKEN`. Pe laptop, cele două stau în `web/.env.local`, care nu intră în repo.
- În Docker, panoul se construiește cu `web/Dockerfile`, din rădăcina repo-ului (pentru `map/`), ca serviciul `web` din `infra/compose.yaml`; `next.config.ts` cere `output: "standalone"` pentru el.
- Tipurile API-ului se generează din `contracts/` cu `npm run api`; `src/lib/api/schema.d.ts` nu se editează de mână.
- Orice cifră din panou are o unealtă MCP corespondentă (testul de paritate din CI).
- Fiecare PR de interfață atașează o captură de ecran.
- Două roluri: `/admin` (redistribuirea personalului) și `/user` (sondajul angajatului). Regulile sunt în `docs/07`, secțiunea „Roluri”.
- Doar agregate; eticheta „date simulate” este mereu vizibilă când datele sunt simulate.
- `AGENT_UI=1` pornește secțiunea „Agent” din `/admin` (supravegherea agentului de operațiuni; datele vin de la API prin rutele `/api/server/agent` și din fluxul live); orice altă valoare sau lipsa ei o ascunde. Se citește pe server la fiecare cerere (`src/lib/agent/flag.ts`), deci aceeași imagine merge cu ea pornită sau oprită.
