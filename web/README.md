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
| `/admin` | Panoul, cu redistribuirea personalului, trimiterea voluntarilor și controlul simulării |
| `/user` | Panoul angajatului sau al voluntarului, cu sondajul „Pot / Nu pot” |

Ca să testezi fluxul, deschide `/admin` și `/user` în două taburi ale aceluiași browser.

Deocamdată nu există API în spate. Publicul vine din `src/lib/simulare.ts`, iar ceasul, personalul și cererile stau în `localStorage`, prin `src/lib/stare-demo.ts`; aceste două module se înlocuiesc cu clientul generat din `contracts/`.

## Harta

`src/lib/harta.ts` citește harta comună din `map/demo-map.geojson`: zonele, porțile, aleile și capacitățile nu sunt scrise în `web/`. Desenul este în `src/components/panou/harta.tsx`, cu MapLibre GL și fără hartă de fundal de pe internet. `src/lib/trasee.ts` plimbă telefoanele simulate pe alei; cu API-ul, pozițiile vin din fluxul live (`LiveDot`). Aleile nu trec prin API, deci rămân citite din fișier.

MapLibre își pornește worker-ul din `public/maplibre/`, copiat automat la `npm install`. Pentru că harta stă în afara directorului `web/`, o imagine Docker a panoului are nevoie de rădăcina repo-ului ca context de build.

Culorile, razele și spațierile se schimbă doar în `src/app/globals.css`.
