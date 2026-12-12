# Contractele FestFlow, v1

Tot ce schimbă două componente între ele este definit aici: API-ul, formatul evenimentelor de locație, citirile senzorilor, citirile de coadă și uneltele MCP. Acoperă doar varianta de semifinală din `docs/01-semifinala.md`.

## Fișiere

| Fișier | Ce este | Se editează de mână |
| --- | --- | --- |
| `openapi.yaml` | API-ul, OpenAPI 3.1. **Sursa** pentru toate schemele. | Da |
| `mcp/tools.src.yaml` | Cele șapte unelte MCP de citire: nume, descriere, parametri, schema întoarsă | Da |
| `schemas/location-event.schema.json` | JSON Schema pentru un eveniment de locație | Nu, generat |
| `schemas/sensor-reading.schema.json` | JSON Schema pentru o citire de senzor | Nu, generat |
| `schemas/queue-reading.schema.json` | JSON Schema pentru o citire de coadă de la un stand | Nu, generat |
| `mcp/tools.json` | Uneltele MCP cu `inputSchema` și `outputSchema` complete | Nu, generat |
| `examples/` | Exemple valide de evenimente, citiri și loturi | Da |
| `examples/invalid/` | Exemple care trebuie respinse; fiecare încalcă o singură regulă | Da |
| `scripts/build.py` | Generează fișierele derivate și verifică exemplele | Da |
| `scripts/check.sh` | Toate verificările, inclusiv generarea clientului TypeScript | Da |

După orice schimbare în `openapi.yaml` sau `mcp/tools.src.yaml`:

```bash
uv run contracts/scripts/build.py
```

```bash
contracts/scripts/check.sh
```

`/` și `/health` sunt operaționale și nu fac parte din contract.

## Clienți

Clienții nu se scriu de mână și nu se salvează în `contracts/`. Fiecare domeniu îi generează la el.

**TypeScript (`web/`)**, cu `openapi-typescript` și `openapi-fetch`:

```bash
npx openapi-typescript@7 ../contracts/openapi.yaml -o src/lib/api/schema.d.ts
```

Fluxul live (`GET /v1/events/{event_id}/live`) se citește cu `fetch`, nu cu `EventSource`, care nu poate trimite antetul `Authorization`. Tipurile mesajelor sunt `components["schemas"]["LivePositions"]`, `["Occupancy"]`, `["ZoneActivity"]`, `["SensorCounts"]`, `["Clock"]` și `["AggregatesUpdated"]`.

**Swift (`ios/`)**, cu `swift-openapi-generator`. Generatorul vrea documentul lângă sursele pachetului `APIClient`, deci acolo stă o legătură simbolică spre `contracts/openapi.yaml`, plus `openapi-generator-config.yaml`:

```yaml
generate:
  - types
  - client
accessModifier: public
namingStrategy: idiomatic
```

Documentul este un singur fișier, fără referințe externe, tocmai pentru că generatorul Swift nu le urmărește.

**Python (`backend/`, `simulator/`)**: modelele Pydantic se scriu după `openapi.yaml`, iar specificația exportată din FastAPI se compară cu acest fișier. Răspunsurile se serializează fără câmpurile goale (`response_model_exclude_none=True`). Simulatorul își poate valida evenimentele cu fișierele din `schemas/`.

## Acces

Un singur token fix, trimis ca `Authorization: Bearer <token>` la fiecare apel, inclusiv la `/mcp`. Backend-ul și clienții îl iau din configurarea lor; numele variabilei îl stabilesc `backend/` și `infra/` (`/mcp` folosește deja `MCP_TOKEN`). Tokenul nu se scrie în repo, nici în exemple.

## Identificatori

| Ce | Formă | Exemple |
| --- | --- | --- |
| Telefon (`device_id`), eveniment de locație și citire de senzor (`id`), citire de coadă (`reading_id`) | UUID generat de client; serverul nu ține cont de majuscule și răspunde cu litere mici | `3f2b8f2e-6c1d-4e0a-9b57-2f8f0f6f5c10` |
| Eveniment, zonă, poartă, senzor, punct de interes, artist, concert | Text stabil: litere mici fără diacritice, cifre, cratime (`^[a-z0-9]+(-[a-z0-9]+)*$`, cel mult 64 de caractere) | `arena`, `sala-comedie`, `poarta-vest`, `senzor-poarta-vest`, `partener-red-bull`, `asap-rocky` |

Două nume care se pot încurca: `event_id` este festivalul, iar `id` dintr-un eveniment de locație este UUID-ul acelui eveniment.

### Zone

Id-urile zonelor, ale porților, ale senzorilor și ale punctelor de interes sunt cele din harta demo (`map/demo-map.geojson`, descrisă în `map/README.md`), neschimbate. Numele afișate sunt în română, id-urile și cheile în engleză sau fără diacritice.

- `GET /v1/events/{event_id}/zones` întoarce elementele `perimeter` și `zone` din hartă, cu proprietățile lor: `kind`, `id`, `name`, `zone_type`, `requires_ticket`, `capacity`, `area_m2`, `stage_name`, `monitor_circle`. Id-ul unui element este `properties.id`; elementele nu au `id` la rădăcină.
- Tipurile de zonă sunt `promenade`, `stage`, `bar`, `stand`, `attraction`. Harta de azi nu are nicio zonă `promenade`: promenada este ce rămâne din perimetru în afara zonelor. Valoarea rămâne în `ZoneType`, pentru că scoaterea ei ar fi o schimbare incompatibilă.
- Zonele nu se suprapun, deci un punct cade în cel mult o zonă. Perimetrul le cuprinde pe toate și are propriul id (`perimetru`), diferit de al oricărei zone.
- Într-un eveniment `zone_enter` sau `zone_exit`, `zone_id` poate fi o zonă sau perimetrul. Ocuparea incintei se numără din intrările și ieșirile din perimetru.
- Porțile sunt puncte, nu zone. Apar doar prin senzorii lor, în `GET /v1/events/{event_id}/sensors` (`gate_id`, `zone_id`).
- Aleile și nodurile din hartă nu trec prin API; simulatorul le citește direct din fișier.

### Puncte de interes

- Standurile, toaletele, barurile, activările partenerilor și serviciile sunt **puncte de interes**: 177 în harta demo, fiecare cu o categorie dintr-o listă închisă (`PoiCategory`: `toilet`, `food`, `drink`, `shop`, `activation`, `attraction`, `service`, `medical`).
- `GET /v1/events/{event_id}/pois` întoarce elementele `poi` din hartă, neschimbate, cu filtrele opționale `category` și `zone_id`. Proprietăți obligatorii: `kind` (`poi`), `id`, `name`, `category`, `zone_id`; opționale: `brand`, `legend`, `legend_section`, `footprint_m`. Geometria este un `Point`.
- Punctele de interes nu sunt zone. Un stand are 3–6 m, sub eroarea GPS, deci nu este geofence: id-ul unui punct **nu apare niciodată** ca `zone_id` într-un `zone_enter` sau `zone_exit`, iar schema evenimentelor de locație nu se schimbă.
- `zone_id` al unui punct este zona care îl conține sau perimetrul, deci id-ul unui element din `/zones`. Cifrele din telefoane (ocupare, vizite, timp petrecut) sunt ale acelei zone; nu există cifre din GPS pe stand. Singura cifră pe stand este coada numărată de senzorul lui de coadă (`GET /v1/events/{event_id}/queues`).
- Id-ul unui punct de interes este unic în toată harta, nu doar între puncte.
- `/zones` nu se schimbă și nu întoarce puncte: clienții generați îl decodează ca poligoane.

## Timp

- Orice moment este în UTC, cu `Z` și fără fracțiuni de secundă: `2025-07-12T21:00:00Z`. Un moment cu decalaj (`+03:00`) este respins.
- Fusul orar al locului (`Europe/Bucharest`) stă în `Event.timezone` și se folosește doar la afișare.
- Duratele sunt în secunde.
- **Seara evenimentului.** Programul trece de miezul nopții, deci cifrele se cer pe seri, nu pe zile. O seară se numește după data locală la care începe: concertul lui A$AP Rocky de la 00:00 pe 13 iulie ține de seara `2025-07-12`. Ferestrele exacte sunt în `Event.evenings`.
- Curbele și seriile au intervale de 15 minute; `starts_at` este inclus, `ends_at` nu. Senzorii se adună pe 5 minute.

### Timp simulat

Seara din demo este 12 iulie 2025 și rulează accelerat, de exemplu 12 ore în 10 minute (viteza 72). De aceea există două ceasuri:

- **ceasul real** (`wall`), cel de pe perete în ziua demo-ului;
- **ceasul evenimentului** (`event`), ora din seara simulată.

`GET /v1/clock` spune cum se trece de la unul la celălalt:

```
event = anchor_event + (wall − anchor_wall) × speed     cât ceasul merge
event = anchor_event                                    cât simularea e în pauză
```

Reguli:

1. Simulatorul pornește seara cu `PUT /v1/simulation/clock` (`now`, `speed`, `running`) și îl apelează din nou la pauză sau la schimbarea vitezei.
2. Fiecare eveniment de locație, fiecare citire de senzor și fiecare citire de coadă spune pe ce ceas este, prin `time_basis`. Duratele din același mesaj (`eta_seconds`, `window_seconds`, `wait_seconds`) sunt pe același ceas. Simulatorul trimite `event`. iPhone-urile reale și senzorul real trimit `wall`, iar serverul le așază pe ceasul evenimentului. Așa apar pe aceeași hartă și în aceeași seară cu telefoanele virtuale.
3. În răspunsuri, toate momentele (`as_of`, `starts_at`, `occurred_at`) și toate duratele sunt pe ceasul evenimentului. Excepțiile sunt numite explicit: `wall_now`, `anchor_wall`, `created_at`, `registered_at`, `updated_at`.
4. Regulile de localizare (2 minute pentru o vizită, puncte la 1–2 minute) se aplică tot pe ceasul evenimentului.
5. Fără simulare, ceasul este în modul `real`: viteza 1, iar cele două ceasuri coincid.
6. `POST /v1/simulation/reset` golește seara ca să poată fi rulată din nou. Este singura cale prin care `location_events` pierde rânduri; altfel tabelul este doar adăugat.

## Unități și cifre

| Mărime | Unitate | Sufix |
| --- | --- | --- |
| Distanță, precizie, rază | metri | `_m` |
| Arie | metri pătrați | `_m2` |
| Durată | secunde | `_seconds` |
| Coordonate | grade zecimale, WGS84 | `lat`, `lon` |
| Poziții GeoJSON | `[lon, lat]` | |
| Capacitate, `people` | oameni | |
| `devices`, `value` | telefoane | |

**Oameni și telefoane.** Aplicația vede un eșantion. `devices` sunt telefoanele văzute, iar `people` sunt oamenii estimați: telefoanele înmulțite cu factorul de scalare din `GET /v1/events/{event_id}/data-quality`. Când nu există reper (`basis: none`), factorul este 1 și cifrele sunt doar un indice relativ.

**Cifre ascunse.** Panoul și MCP arată doar agregate. O cifră care se sprijină pe 1–9 telefoane are `hidden: true` și nu are valoare:

```json
{ "hidden": true }
```

```json
{ "hidden": false, "people": 9100, "devices": 1820 }
```

- Ascuns nu înseamnă zero. Zero telefoane se arată ca zero.
- Dacă una dintre părțile `ticket` și `promenade` este ascunsă, se ascunde și cealaltă; totalul rămâne.
- Trecerile numărate de senzori nu vin din date personale și nu se ascund. Un senzor care tace are `status: no_data` și nicio cifră.
- La fel cozile de la standuri: sunt numărători într-un punct, exacte și fără identitate, deci nu se ascund nici sub 10 oameni. O coadă fără citire în ultimele 5 minute de pe ceasul evenimentului are `status: no_data` și nu se arată ca liberă.
- Două excepții, amândouă în afara MCP: statisticile unui telefon le cere doar telefonul respectiv (panoul le cere doar pentru marionete), iar punctele de pe harta live nu au identitate (`dot_id` este generat pe conexiune).
- Statisticile unui telefon au și vizitele lui din seara cerută (`visits`: zonă, început, sfârșit) și intervalul din perimetru (`stay`), pentru povestea „Festivalul tău” din aplicație. Sunt intervale pe zone, fără coordonate, derivate la citire din evenimentele telefonului, deci dispar odată cu ele. Nu apar în alt răspuns, în fluxul live sau în MCP, iar panoul nu le afișează nici pentru marionete.

**Câmpuri goale.** Un câmp fără valoare lipsește din răspuns. `null` nu apare nicăieri.

**Date simulate.** Fiecare răspuns cu cifre are `simulated`. Telefoanele, citirile de senzor și citirile de coadă poartă `virtual`.

## Ingestie

- `POST /v1/location-events` și `POST /v1/sensor-readings` primesc loturi de cel mult 1.000 de elemente și sunt idempotente după `id`.
- Un răspuns 200 închide lotul: clientul șterge din coadă tot ce a trimis, inclusiv elementele din `rejected`. Un element care nu respectă schema ajunge în `rejected` și nu strică restul lotului.
- 422 apare doar când lotul întreg nu poate fi citit; clientul îl aruncă. La 401, la 5xx și la o eroare de rețea, lotul rămâne în coadă și se retrimite.
- Un telefon se înregistrează (`PUT /v1/devices/{device_id}`) înainte să trimită evenimente. Simulatorul își creează telefoanele dintr-un singur apel, `POST /v1/simulation/devices`.
- `POST /v1/queue-readings` primește citirile senzorilor de coadă de la standuri, în loturi de cel mult 500, idempotent după `reading_id`, cu aceleași reguli. Un `poi_id` care nu este în hartă ajunge în `rejected`, cu motivul `unknown_poi`. `GET /v1/events/{event_id}/queues` întoarce coada de acum pe fiecare punct: `waiting`, `wait_seconds`, `level` (`free`, `moderate`, `busy`), `trend` (`falling`, `steady`, `rising`) și `status`. Regulile sunt în schema `PoiQueue`.
- Tipurile de eveniment: `zone_enter`, `zone_exit`, `location` și `approach`. ETA-ul vine ca `approach`, prin aceeași coadă, și nu conține coordonate.
- Senzorii, reali sau virtuali, numără toți oamenii care trec prin poartă, cu sau fără aplicație. Din raportul dintre ei și telefoane iese factorul de scalare (`ScalingFactor` din `openapi.yaml`). Cine trimite citiri trimite cel puțin una la 20 de secunde reale, chiar și cu zero treceri; după 60 de secunde de tăcere, senzorul apare cu `no_data`.

## Unelte MCP

Fiecare unealtă întoarce exact schema endpoint-ului ei, deci aceeași cifră ca panoul. `scripts/build.py` verifică asta.

| Unealtă | Endpoint | Schema |
| --- | --- | --- |
| `get_live_occupancy` | `GET /v1/events/{event_id}/occupancy` | `Occupancy` |
| `get_dwell_stats` | `GET /v1/events/{event_id}/dwell` | `Dwell` |
| `get_arrival_forecast` | `GET /v1/events/{event_id}/arrivals` | `Arrivals` |
| `get_artist_forecast` | `GET /v1/events/{event_id}/forecast` | `Forecast` |
| `get_visitor_split` | `GET /v1/events/{event_id}/visitor-split` | `VisitorSplit` |
| `get_data_quality` | `GET /v1/events/{event_id}/data-quality` | `DataQuality` |
| `get_pois` | `GET /v1/events/{event_id}/pois` | `PoiCollection` |

`event_id` este opțional la toate; fără el, unealta folosește evenimentul demo. Răspunsul se întoarce ca `structuredContent`.

## Schimbări

O schimbare de contract este un PR separat, direct în `main`, unul singur deschis la un moment dat. Adăugarea unui câmp opțional este compatibilă. Redenumirea sau ștergerea unui câmp, o valoare nouă într-un `enum` și un câmp nou obligatoriu nu sunt, și se anunță în PR.
