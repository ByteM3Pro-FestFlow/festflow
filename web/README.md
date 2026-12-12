# FestFlow web

Panoul live al serii, în Next.js, cu două roluri.

```bash
npm install
npm run dev     # http://localhost:3000
npm run lint
npm run build
```

| Adresă | Ce este |
| --- | --- |
| `/` | Alegerea rolului |
| `/admin` | Panoul, cu redistribuirea personalului, trimiterea angajaților la promovare și controlul simulării |
| `/user` | Panoul angajatului, cu sondajul „Pot / Nu pot” |
| `/live` | Harta live din API: câți oameni sunt în fiecare zonă, sosirile și iPhone-urile echipei, trase pe hartă |

Ca să testezi fluxul, deschide `/admin` și `/user` în două taburi ale aceluiași browser.

Deocamdată `/admin` și `/user` nu au API în spate. Publicul vine din `src/lib/simulare.ts`, iar ceasul, personalul și cererile stau în `localStorage`, prin `src/lib/stare-demo.ts`; aceste două module se înlocuiesc cu clientul generat din `contracts/`.

## Pagina live

Spre deosebire de `/admin` și `/user`, `/live` arată doar date din API. Are nevoie de două variabile pe server:

```bash
API_URL=http://127.0.0.1:8000 API_TOKEN=... npm run dev
```

Tokenul nu ajunge în browser. Pagina trece prin trei rute din `src/app/api`: fluxul live, lista marionetelor cu timpul lor pe zone și mutarea unei marionete. Nicio rută nu golește seara și nu schimbă ceasul.

- Sosirile vin din mesajul `zone_activity`; regulile lor sunt în `docs/07-panouri-web-design.md`.
- iPhone-urile apar când rulează puntea din `ios/scripts/iphone-bridge.py`. Se trag pe hartă sau se mută din lista „Mută în…”.
- Dacă rulezi seara a doua oară, pornește simulatorul cu `--publish --reset-api`, altfel se amestecă cele două rulări.
- Tipurile din `src/lib/api/schema.d.ts` sunt generate: `npx openapi-typescript@7 ../contracts/openapi.yaml -o src/lib/api/schema.d.ts`.

## Harta

`src/lib/harta.ts` citește harta comună din `map/demo-map.geojson`: zonele, porțile, aleile și capacitățile nu sunt scrise în `web/`. Desenul este în `src/components/panou/harta.tsx`, cu MapLibre GL și fără hartă de fundal de pe internet. `src/lib/trasee.ts` plimbă telefoanele simulate pe alei; cu API-ul, pozițiile vin din fluxul live (`LiveDot`). Aleile nu trec prin API, deci rămân citite din fișier.

MapLibre își pornește worker-ul din `public/maplibre/`, copiat automat la `npm install`. Pentru că harta stă în afara directorului `web/`, o imagine Docker a panoului are nevoie de rădăcina repo-ului ca context de build.

Culorile, razele și spațierile se schimbă doar în `src/app/globals.css`.
