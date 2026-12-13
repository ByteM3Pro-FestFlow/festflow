# Contractele FestFlow, v1

Tot ce schimbă două componente între ele este definit aici: API-ul, formatul evenimentelor de locație, citirile senzorilor, citirile de coadă, tabloul operațional, comenzile pentru simulator, deciziile agentului și uneltele MCP. Acoperă doar varianta de semifinală din `docs/01-semifinala.md`.

## Fișiere

| Fișier | Ce este | Se editează de mână |
| --- | --- | --- |
| `openapi.yaml` | API-ul, OpenAPI 3.1. **Sursa** pentru toate schemele. | Da |
| `mcp/tools.src.yaml` | Cele paisprezece unelte MCP de citire: nume, descriere, parametri, schema întoarsă | Da |
| `schemas/location-event.schema.json` | JSON Schema pentru un eveniment de locație | Nu, generat |
| `schemas/sensor-reading.schema.json` | JSON Schema pentru o citire de senzor | Nu, generat |
| `schemas/queue-reading.schema.json` | JSON Schema pentru o citire de coadă de la un stand | Nu, generat |
| `schemas/operations-update.schema.json` | JSON Schema pentru tabloul operațional trimis de simulator | Nu, generat |
| `schemas/simulation-command.schema.json` | JSON Schema pentru o comandă din coada simulatorului | Nu, generat |
| `schemas/command-result.schema.json` | JSON Schema pentru rezultatul unei comenzi | Nu, generat |
| `mcp/tools.json` | Uneltele MCP cu `inputSchema` și `outputSchema` complete | Nu, generat |
| `examples/` | Exemple valide de evenimente, citiri, loturi, tablouri operaționale, comenzi și rezultate | Da |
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

Fluxul live (`GET /v1/events/{event_id}/live`) se citește cu `fetch`, nu cu `EventSource`, care nu poate trimite antetul `Authorization`. Tipurile mesajelor sunt `components["schemas"]["LivePositions"]`, `["Occupancy"]`, `["ZoneActivity"]`, `["SensorCounts"]`, `["Clock"]`, `["AggregatesUpdated"]`, `["OperationsUpdated"]`, `["Decision"]` și `["AgentState"]`. Chatul cu agentul (`POST /v1/events/{event_id}/agent/chat`) se citește la fel.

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
| Eveniment, zonă, poartă, senzor, punct de interes, artist, concert, incident | Text stabil: litere mici fără diacritice, cifre, cratime (`^[a-z0-9]+(-[a-z0-9]+)*$`, cel mult 64 de caractere) | `arena`, `sala-comedie`, `poarta-vest`, `senzor-poarta-vest`, `partener-red-bull`, `asap-rocky`, `incident-3` |
| Alee (`PathId`) | Cele două noduri din hartă, despărțite de două cratime | `j-sud--j-arena` |
| Decizie, acțiune, comandă, regulă a agentului | UUID generat de server | `6b1f0c52-7d3e-4a2b-9c41-0e5f8a7d2b90` |
| Rularea simulatorului (`run_id`) | Text ales de simulator, altul la fiecare rulare, cel mult 64 de caractere | `seara-agent-7f3a` |

Două nume care se pot încurca: `event_id` este festivalul, iar `id` dintr-un eveniment de locație este UUID-ul acelui eveniment.

### Zone

Id-urile zonelor, ale porților, ale senzorilor și ale punctelor de interes sunt cele din harta demo (`map/demo-map.geojson`, descrisă în `map/README.md`), neschimbate. Numele afișate sunt în română, id-urile și cheile în engleză sau fără diacritice.

- `GET /v1/events/{event_id}/zones` întoarce elementele `perimeter` și `zone` din hartă, cu proprietățile lor: `kind`, `id`, `name`, `zone_type`, `requires_ticket`, `capacity`, `area_m2`, `stage_name`, `monitor_circle`. Id-ul unui element este `properties.id`; elementele nu au `id` la rădăcină.
- Tipurile de zonă sunt `promenade`, `stage`, `bar`, `stand`, `attraction`. Harta de azi nu are nicio zonă `promenade`: promenada este ce rămâne din perimetru în afara zonelor. Valoarea rămâne în `ZoneType`, pentru că scoaterea ei ar fi o schimbare incompatibilă.
- Zonele nu se suprapun, deci un punct cade în cel mult o zonă. Perimetrul le cuprinde pe toate și are propriul id (`perimetru`), diferit de al oricărei zone.
- Într-un eveniment `zone_enter` sau `zone_exit`, `zone_id` poate fi o zonă sau perimetrul. Ocuparea incintei se numără din intrările și ieșirile din perimetru.
- Porțile sunt puncte, nu zone. Apar doar prin senzorii lor, în `GET /v1/events/{event_id}/sensors` (`gate_id`, `zone_id`).
- Aleile și nodurile din hartă nu au un endpoint; simulatorul le citește direct din fișier. Id-ul unei alei apare doar în tabloul operațional și în comenzi (`PathId`).

### Puncte de interes

- Standurile, toaletele, barurile, activările partenerilor și serviciile sunt **puncte de interes**: 177 în harta demo, fiecare cu o categorie dintr-o listă închisă (`PoiCategory`: `toilet`, `food`, `drink`, `shop`, `activation`, `attraction`, `service`, `medical`).
- `GET /v1/events/{event_id}/pois` întoarce elementele `poi` din hartă, neschimbate, cu filtrele opționale `category` și `zone_id`. Proprietăți obligatorii: `kind` (`poi`), `id`, `name`, `category`, `zone_id`; opționale: `brand`, `legend`, `legend_section`, `footprint_m`. Geometria este un `Point`.
- Punctele de interes nu sunt zone. Un stand are 3–6 m, sub eroarea GPS, deci nu este geofence: id-ul unui punct **nu apare niciodată** ca `zone_id` într-un `zone_enter` sau `zone_exit`, iar schema evenimentelor de locație nu se schimbă.
- `zone_id` al unui punct este zona care îl conține sau perimetrul, deci id-ul unui element din `/zones`. Cifrele din telefoane (ocupare, vizite, timp petrecut) sunt ale acelei zone; nu există cifre din GPS pe stand. Singura cifră pe stand este coada numărată de senzorul lui de coadă (`GET /v1/events/{event_id}/queues`).
- Id-ul unui punct de interes este unic în toată harta, nu doar între puncte.
- `/zones` nu se schimbă și nu întoarce puncte: clienții generați îl decodează ca poligoane.

## Timp

- Orice moment este în UTC, cu `Z` și fără fracțiuni de secundă: `2025-07-12T21:00:00Z`. Un moment cu decalaj (`+03:00`) este respins.
- Fusul orar al locului (`Europe/Bucharest`) stă în `Event.timezone`; se folosește la afișare și, pe server, doar pentru ora 12:00 din „Seara implicită”.
- Duratele sunt în secunde.
- **Seara evenimentului.** Programul trece de miezul nopții, deci cifrele se cer pe seri, nu pe zile. O seară se numește după data locală la care începe: concertul lui A$AP Rocky de la 00:00 pe 13 iulie ține de seara `2025-07-12`. Ferestrele exacte sunt în `Event.evenings`. Fără parametrul `evening`, seara se alege după regula din „Seara implicită”.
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
3. În răspunsuri, toate momentele (`as_of`, `starts_at`, `occurred_at`) și toate duratele sunt pe ceasul evenimentului. Excepțiile sunt numite explicit: `wall_now`, `anchor_wall`, `created_at`, `registered_at`, `updated_at`, `received_at` și durata `age_seconds`.
4. Regulile de localizare (2 minute pentru o vizită, puncte la 1–2 minute) se aplică tot pe ceasul evenimentului.
5. Fără simulare, ceasul este în modul `real`: viteza 1, iar cele două ceasuri coincid.
6. `POST /v1/simulation/reset` golește seara ca să poată fi rulată din nou. Este singura cale prin care `location_events` pierde rânduri; altfel tabelul este doar adăugat.

### Seara implicită

Rutele care dau cifrele unei seri și uneltele MCP care le corespund primesc seara în parametrul `evening`. O seară cerută explicit are mereu întâietate, iar răspunsul unei rute care primește `evening` spune în câmpul `evening` ce seară a folosit (programul o spune pe fiecare concert). Fără ea, seara se alege după „acum” de pe ceasul evenimentului, nu de pe cel real, și după ferestrele din `Event.evenings`:

1. seara în curs, dacă `starts_at` ≤ acum < `ends_at`;
2. între două seri, cea abia încheiată, până la 12:00 ora locală (`Event.timezone`) din ziua în care s-a încheiat; de la 12:00, următoarea;
3. înainte de prima seară, prima; după ce ultima s-a încheiat, chiar și după 12:00, ultima.

Serile nu se suprapun. Dacă o seară se încheie la 12:00 sau mai târziu, următoarea se alege imediat. Ziua este cea locală a lui `ends_at`. Regula depinde doar de „acum”: după o mutare înapoi a ceasului, răspunsul este cel al noii ore.

O citire de la o poartă sau de la o coadă ține de seara pe care regula de mai sus o alege la momentul citirii (`measured_at`); seara `2025-07-12` adună deci citirile de la 12:00 pe 12 iulie până la 12:00 pe 13 iulie, ora locală. Factorul de scalare se numără pe aceeași fereastră: intrările telefoanelor din eșantion și citirile de la porți din reper, până la același moment. Curbele, seriile și vizitele din telefoane (timpul petrecut, intervalele sosirilor, ale împărțirii vizitatorilor și ale prognozei, vizitele și șederea unui telefon) rămân tăiate între `starts_at` și `ends_at`. Cifrele de „acum” și cele care privesc înainte (de exemplu `now`, `next_15m`, `next_30m`, `next_60m`, cardurile pe artist, `in_venue`) nu sunt tăiate de fereastra serii.

Seara simulată rulează de la 17:00 la 06:30, deci trece de sfârșitul oficial al serii (06:00). Cu regula de mai sus, un apel fără `evening` (uneltele MCP, inelele și cronometrele marionetelor din panou) și unul cu `evening=2025-07-12` (restul panoului) dau aceeași cifră pe toată durata ei. Ocuparea, calitatea datelor (factorul de scalare), cozile, necesarul pe porți (prin sosirile din `/arrivals`) și mesajele `occupancy` și `sensors` din fluxul live nu primesc `evening`, dar folosesc aceeași seară implicită. Dintre răspunsurile lor, doar mesajul `sensors` (`SensorCounts`) are câmpul `evening`; celelalte nu îl au. `GET /v1/events/{event_id}/lineup` nu alege o seară: fără `evening`, întoarce tot programul. Cât ceasul este în modul `real`, evenimentul demo este în trecut, deci implicit iese ultima lui seară, `2025-07-13`.

Exemple pentru evenimentul demo, cu serile `2025-07-10`–`2025-07-13`, fiecare de la 18:00 la 06:00, în `Europe/Bucharest` (UTC+3 în iulie):

| Acum, pe ceasul evenimentului | Ora locală | Seara aleasă | De ce |
| --- | --- | --- | --- |
| `2025-07-09T12:00:00Z` | 9 iulie, 15:00 | `2025-07-10` | Înainte de prima seară |
| `2025-07-12T14:30:00Z` | 12 iulie, 17:30 | `2025-07-12` | Seara `2025-07-11` s-a încheiat la 06:00 și a trecut de 12:00 |
| `2025-07-12T14:59:59Z` | 12 iulie, 17:59:59 | `2025-07-12` | Cu o secundă înainte de `starts_at`; a trecut de 12:00 |
| `2025-07-12T21:00:00Z` | 13 iulie, 00:00 | `2025-07-12` | Seara în curs |
| `2025-07-13T03:00:00Z` | 13 iulie, 06:00:00 | `2025-07-12` | Exact `ends_at`: nu mai este în curs, dar rămâne până la 12:00 |
| `2025-07-13T03:15:00Z` | 13 iulie, 06:15 | `2025-07-12` | Încheiată de 15 minute |
| `2025-07-13T08:59:59Z` | 13 iulie, 11:59:59 | `2025-07-12` | Încă înainte de 12:00 |
| `2025-07-13T09:00:00Z` | 13 iulie, 12:00:00 | `2025-07-13` | De la 12:00, seara următoare |
| `2025-07-14T09:00:00Z` | 14 iulie, 12:00 | `2025-07-13` | Ultima seară s-a încheiat; rămâne ultima |
| `2026-12-13T10:00:00Z` | ceasul în modul `real` | `2025-07-13` | Evenimentul demo este în trecut; rămâne ultima seară |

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
- **Zone de apropiere.** Harta poate avea elemente `kind: approach_zone`: poligoane din afara incintei, late de cel puțin 100 m, fiecare cu `id` și cu `gate_id`, intrarea în complex spre care duce. Telefonul își potrivește singur poziția cu ele și trimite doar `approach_zone_id` pe evenimentul `approach`; în afara incintei nu pleacă nicio coordonată. Poate trimite un `approach` la intrarea într-o zonă și fără un prag nou, cel mult o dată pe seară pentru fiecare zonă. Pentru intrarea spre care vine contează ultimul `approach` al telefonului care numește o zonă, din seara aceea, după ultima ieșire; un id necunoscut hărții se tratează ca lipsă. `GET .../approach-rings` întoarce atunci și `gates`, publicul pe drum spre fiecare intrare în complex, ascuns la toate intrările dacă o intrare sau telefoanele pe drum fără nicio zonă (în total sau pe vreun inel) ar fi între 1 și 9, iar `/gate-staffing` are `arrivals_source: approach_zones`. Contractul numește doar felul elementului și cele două proprietăți; formele sunt ale hărții (`map/README.md`).
- Senzorii, reali sau virtuali, numără toți oamenii care trec prin poartă, cu sau fără aplicație. Din raportul dintre ei și telefoane iese factorul de scalare (`ScalingFactor` din `openapi.yaml`). Cine trimite citiri trimite cel puțin una la 20 de secunde reale, chiar și cu zero treceri; după 60 de secunde de tăcere, senzorul apare cu `no_data`.
- **Cât de sigură e numărătoarea unui senzor real.** Un senzor care deosebește doi sau trei oameni care trec împreună poate trimite, opțional, `people_now` (câți vede acum, 0–3), `inferred_count` (câte treceri din `count` sunt deduse: văzute doar de radar sau doar de laser, iar la o unitate doar cu radar, cele cu urma întreruptă) și `saturated` (a fost la limita lui de ținte, deci `count` este un minim). `GET .../sensors` le întoarce ca `people_now`, `inferred_total` și `saturated` (pe ultimele 5 minute, deci despre `last_5m`, nu despre `total`), plus `calibration`, luată din proprietățile senzorului din hartă; fără ea, senzorul este necalibrat. Senzorii virtuali și cei care nu trimit câmpurile rămân valizi și arată ca până acum.

## Operațiuni și agent

Produsul este un agent de operațiuni supravegheat de om. Contractul îi dă trei straturi.

**Tabloul operațional.** Simulatorul trimite cu `PUT /v1/simulation/operations` tot ce ar ști un centru de operațiuni real: angajații pe posturi și pe roluri, porțile, incidentele, standurile. Fiecare tablou este complet și îl înlocuiește pe cel dinainte. Panoul, agentul și MCP îl citesc din `GET /v1/events/{event_id}/operations`.

- Angajații apar doar ca numere pe post și pe rol. Niciun mesaj din contract nu numește un om, nici măcar printr-un id: o mutare se anulează numind comanda care a făcut-o. Un loc (`Place`) este mereu o poartă, o zonă, o alee, un stand sau un incident, cu nume și fără coordonate, deci tabloul nu poate purta poziția unui angajat sau a unui pacient. Textele libere (`label`, `detail`, `text`) sunt scurte și spun doar felul și locul.
- Sunt date operaționale, deci nu trec prin pragul de 10. Cifrele despre vizitatori din același strat (`arriving_15m`, `notified`, cifrele din `evidence`) îl respectă.
- Un tablou vechi nu se citește ca zero: după 60 de secunde reale fără unul nou, `status` este `no_data`.
- `score` este scorul simulatorului, calculat din adevărul lui. Se arată ca atare și nu ajunge la agent. `score.live` și `score.baselines` (aceeași seară fără dispecer și doar cu dispecerul) au aceleași chei și sunt tăiate la același `as_of`, deci stau una lângă alta.
- `run_id` numește rularea. Comenzile unei rulări nu se aplică în alta.

**Comenzile.** Simulatorul nu primește conexiuni. Citește des `GET /v1/simulation/commands`, aplică fiecare comandă o singură dată, după `id`, și raportează cu `POST /v1/simulation/commands/{command_id}/result` dacă a aplicat-o (`applied`, cu `effect`) sau a refuzat-o (`refused`, cu `reason`). O comandă se aplică întreagă sau deloc. Simulatorul citește și aplică și cât ceasul stă. O comandă fără rezultat după 30 de secunde reale expiră; un rezultat sosit târziu este totuși păstrat, pentru că spune ce s-a întâmplat de fapt.

| `kind` | Ce face | Autonomie | Comanda inversă |
| --- | --- | --- | --- |
| `move_staff` | Trimite un număr de angajați cu un rol la o poartă, o zonă, o alee sau un incident; rămân fixați acolo | `automatic`; spre un incident medical sau de securitate, `needs_acceptance` | `release_staff` cu id-ul comenzii |
| `release_staff` | Eliberează angajații fixați de un `move_staff` | `automatic` | Nu are |
| `set_gate_lanes` | Schimbă culoarele de bază ale unei porți | `automatic` | `set_gate_lanes` cu `previous_lanes` |
| `set_stand_servers` | Schimbă câți oameni servește deodată un stand | `automatic` | `set_stand_servers` cu `previous_servers` |
| `set_gate_open` | Închide sau deschide o poartă | `needs_acceptance` | Aceeași, cu `previous_open` |
| `set_stand_open` | Închide sau deschide un stand | `needs_acceptance` | Aceeași, cu `previous_open` |
| `set_zone_closed` | Închide sau redeschide o zonă | `needs_acceptance` | Aceeași, cu `previous_closed` |
| `set_path_closed` | Închide sau redeschide o alee | `needs_acceptance` | Aceeași, cu `previous_closed` |
| `notify_visitors` | Notificare pentru cei cu aplicația dintr-un loc, cu o alternativă | `needs_acceptance` | Nu are |
| `set_dispatcher` | Pornește sau oprește dispecerul din simulator | `needs_acceptance` | Aceeași, cu `previous_enabled` |

Nivelul de autonomie îl hotărăște codul, după felul acțiunii, nu modelul. În modul `supervised`, și acțiunile `automatic` așteaptă acceptul. Codurile de refuz, ale simulatorului și ale limitelor din backend, sunt în schema `Refusal`; lista se poate lungi, deci un cod necunoscut se tratează ca un refuz obișnuit.

**Deciziile.** O decizie (`Decision`) spune ce a văzut agentul (`evidence`: fiecare cifră cu serviciul care a produs-o și momentul ei), ce a hotărât (`actions`), de ce (`summary`, `reasoning`) și ce a ieșit după 10 minute de pe ceasul evenimentului (`outcome`). Toate cifrele sunt produse de cod; modelul doar alege și explică.

- Omul acceptă, respinge sau anulează o decizie întreagă (`accept`, `reject`, `undo`). Cele trei apeluri sunt idempotente, deci un buton apăsat de două ori nu trimite două comenzi.
- Stările unei acțiuni: `proposed` → `executing` → `applied` → `undoing` → `undone`, cu ieșirile `refused` (de limitele din cod sau de simulator), `failed` (simulatorul nu a răspuns), `rejected` (de om) și `expired`. Trecerile sunt în schema `ActionStatus`.
- O propunere poate fi acceptată cel puțin 10 minute de pe ceasul evenimentului și cel puțin 60 de secunde reale. O acțiune aplicată se poate anula 30 de minute de pe ceasul evenimentului și cel puțin 120 de secunde reale (`undo_until`); la acel moment backend-ul eliberează singur angajații mutați, în orice mod al agentului, deci nicio fixare nu rămâne fără capăt (cei trimiși la un incident rămân până se încheie incidentul). O acțiune nu se mai poate anula după ce alta, mai nouă, a schimbat aceeași valoare; un `move_staff` se poate anula oricând în acest interval.
- O decizie se schimbă după ce apare. `revision` crește la fiecare schimbare; `GET .../agent/decisions?after_revision=` aduce ce s-a schimbat, în ordinea `revision`, și se repetă până la o listă goală. Fluxul live trimite decizia întreagă la fiecare schimbare (`decision`), dar nu la conectare: panoul citește întâi lista.
- `GET` și `PUT .../agent/mode`: `off`, `supervised`, `autonomous`. `status: paused` înseamnă că agentul ar trebui să meargă, dar s-a oprit singur; dispecerul lucrează mai departe.
- Regulile organizatorului (`.../agent/policies`) sunt texte scurte. Le adaugă doar omul; chatul poate doar propune una (`policy_proposal`).
- Chatul (`POST .../agent/chat`) doar citește: din el nu pleacă nicio comandă.
- `GET .../gate-staffing` și `GET .../situation` sunt intrările agentului: necesarul pe porți, cu regula și setările dispecerului, dar privind 15 minute înainte, și problemele găsite de reguli fixe. Id-ul unei probleme este felul ei, două puncte și locul: `gate-understaffed:poarta-vest`.
- `POST /v1/simulation/reset` șterge și tabloul operațional, comenzile, deciziile și problemele; rămân modul agentului și regulile organizatorului. Un tablou cu alt `run_id` nu șterge nimic: comenzile fără rezultat și propunerile neacceptate ale rulării vechi expiră.
- Un tablou care numește un loc care nu este în harta evenimentului este respins cu 422, iar un incident are ca id doar un număr de ordine (`incident-3`). Răspunsurile la citiri nu au 422: o citire greșită primește 404, ca în tot contractul.

Momentele urmează regula din „Timp simulat”: `as_of`, `decided_at`, `applied_at`, `expires_at`, `undo_until`, `first_seen_at`, `opened_at` sunt pe ceasul evenimentului; `created_at`, `updated_at`, `received_at` și durata `age_seconds` sunt pe ceasul real.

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
| `get_operations` | `GET /v1/events/{event_id}/operations` | `Operations` |
| `get_gate_staffing` | `GET /v1/events/{event_id}/gate-staffing` | `GateStaffing` |
| `get_situation` | `GET /v1/events/{event_id}/situation` | `Situation` |
| `list_decisions` | `GET /v1/events/{event_id}/agent/decisions` | `DecisionList` |
| `get_decision` | `GET /v1/events/{event_id}/agent/decisions/{decision_id}` | `Decision` |
| `get_agent_state` | `GET /v1/events/{event_id}/agent/mode` | `AgentState` |
| `list_policies` | `GET /v1/events/{event_id}/agent/policies` | `PolicyList` |

`event_id` este opțional la toate; fără el, unealta folosește evenimentul demo. Răspunsul se întoarce ca `structuredContent`. Toate sunt doar de citire: prin MCP nu se acceptă, nu se anulează și nu se trimite nicio comandă. Niciuna nu întoarce ceva despre o persoană, vizitator sau angajat.

## Schimbări

O schimbare de contract este un PR separat, direct în `main`, unul singur deschis la un moment dat. Adăugarea unui câmp opțional este compatibilă. Redenumirea sau ștergerea unui câmp, o valoare nouă într-un `enum` și un câmp nou obligatoriu nu sunt, și se anunță în PR.
