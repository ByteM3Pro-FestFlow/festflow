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
| `/admin` | Aplicația de staff, rolul admin: redistribuirea personalului, trimiterea angajaților la promovare și derularea simulării |
| `/user` | Aceeași aplicație, rolul angajat: cererea adminului cu drumul până acolo și zona lui |
| `/live` | Harta live din API: câți oameni sunt în fiecare zonă, sosirile și iPhone-urile echipei, trase pe hartă |

Ca să testezi fluxul, deschide `/admin` într-o fereastră și `/user` în alta, pe același PC sau pe alt dispozitiv: cererea adminului apare la angajat în cel mult două secunde.

Scheletul aplicației de staff este `src/components/staff/aplicatie.tsx`, iar regulile de stil după ghidurile Apple sunt în `src/components/staff/hig.css` (`docs/07-panouri-web-design.md`, „Aplicația de staff după ghidurile Apple”).

Cifrele din `/admin` și `/user` vin de la API când serverul are o seară pornită (`docs/07-panouri-web-design.md`, „De unde vin cifrele”). Altfel, publicul vine din `src/lib/simulare.ts`, iar ceasul stă în `localStorage`, prin `src/lib/stare-demo.ts`. Personalul și cererile trec prin același modul, dar se țin în memoria serverului Next.js (`src/app/api/echipa/route.ts`), ca să se vadă pe toate dispozitivele. Aceste module se înlocuiesc cu clientul generat din `contracts/`.

## Pagina live

`/live` arată doar date din API, niciodată simularea din browser. Adresa și tokenul stau în `web/.env.local`, ca la `/admin`:

```bash
API_URL=http://127.0.0.1:8000
API_TOKEN=...
```

Față de `/admin`, browserul mai are două rute: `/api/server/marionete`, cu timpul fiecărei marionete pe zone, și mutarea unei marionete, singura scriere permisă din browser.

- Sosirile vin din mesajul `zone_activity`; regulile lor sunt în `docs/07-panouri-web-design.md`.
- iPhone-urile apar când rulează puntea din `ios/scripts/iphone-bridge.py`. Se trag pe hartă sau se mută din lista „Mută în…”.
- Cele trei puncte de control de pe cardul fiecărui telefon (mutat, spus de telefon, confirmat de server) sunt aceleași ca în aplicație, sub hartă.
- Dacă rulezi seara a doua oară, pornește simulatorul cu `--publish --reset-api`, altfel se amestecă cele două rulări.

### Controlul simulării

Aceeași pagină conduce și simulatorul din `simulator/`: coloana din dreapta are „Urmărire” și „Control”. Harta rămâne una singură și arată ce vine de la API; din simulator se adaugă doar personalul, cozile, ce e închis și provocările.

| Filă | Ce face |
| --- | --- |
| Public | Scenariu sau manual, valuri de oameni, rețea căzută, trafic, artist întârziat |
| Locuri | Zona, intrarea sau aleea aleasă pe hartă: închidere, capacitate, atracție, culoare, evacuare, dirijarea oamenilor |
| Personal | Dispecerul automat, nevoile neacoperite, trimiterea unui om pe hartă |
| Provocări | Formulare construite din ce anunță simulatorul (`hello.challenges`) |
| Setări | Scenariul, repornirea serii, toate setările simulatorului și jurnalul |

- Serverul Next.js ține o singură legătură cu simulatorul (`SIM_URL`, implicit `ws://127.0.0.1:8765/ws`) pentru toate panourile; browserul trece prin `/api/server/simulator`.
- Cu `CONTROL_PIN` setat, comenzile cer PIN-ul; privitul rămâne liber. Fără el, oricine deschide pagina poate conduce simularea.
- Comenzile care arată oameni unul câte unul (`inspect`, `watch`) nu trec prin panou.
- Setările și provocările nu sunt scrise în panou: vin de la simulator, deci una nouă apare singură.
- Fără simulator, pagina arată în continuare telefoanele și senzorii.

## Harta

`src/lib/harta.ts` citește harta comună din `map/demo-map.geojson`: zonele, porțile, aleile și capacitățile nu sunt scrise în `web/`. Desenul este în `src/components/panou/harta.tsx`, cu MapLibre GL și fără hartă de fundal de pe internet. `src/lib/trasee.ts` plimbă telefoanele simulate pe alei; cu API-ul, pozițiile vin din fluxul live (`LiveDot`). Aleile nu trec prin API, deci rămân citite din fișier.

MapLibre își pornește worker-ul din `public/maplibre/`, copiat automat la `npm install`. Pentru că harta stă în afara directorului `web/`, o imagine Docker a panoului are nevoie de rădăcina repo-ului ca context de build.

Culorile, razele și spațierile se schimbă doar în `src/app/globals.css`.
