# Protocolul camerei de control a simulatorului

Simulatorul pornește un singur server local (`uv run festflow-sim run`, implicit `http://127.0.0.1:8765`). Același port servește pagina (`/`, fișierele din `src/festflow_sim/ui/`) și un WebSocket (`/ws`). Pagina nu încarcă nimic din internet.

Coordonatele sunt în metri, în sistemul local al hărții (`x` spre dreapta, `y` în sus, originea în colțul de sud-vest). Timpul `t` este în secunde simulate de la `clock.start_iso`. Id-urile zonelor, porților, nodurilor și aleilor sunt cele din `map/demo-map.toml`.

## De la server

Mesajele text sunt JSON cu câmpul `type`. Mesajele binare sunt cadre cu poziții.

### `hello` (o dată, la conectare și după fiecare `restart`)

```json
{
  "type": "hello", "protocol": 1, "run_id": 3,
  "clock": {"start_iso": "2025-07-12T14:00:00Z", "tz_offset_s": 10800, "closing_t": 46800, "end_t": 48600},
  "map": {
    "id": "harta-demo", "name": "…", "width_m": 574, "height_m": 462,
    "perimeter": {"id": "perimetru", "name": "…", "polygon": [[x, y], …]},
    "zones": [{"index": 0, "id": "arena", "name": "Nibiru Arena", "type": "stage",
               "requires_ticket": true, "capacity": 30000, "polygon": [[x, y], …], "centroid": [x, y]}],
    "gates": [{"id": "poarta-vest", "name": "…", "x": 0, "y": 432, "zone_id": "perimetru", "sensor_id": "senzor-poarta-vest"}],
    "nodes": [{"id": "j-arena", "kind": "junction", "x": 305, "y": 175}],
    "paths": [{"id": "j-sud--j-arena", "from": "j-sud", "to": "j-arena", "type": "promenade", "width_m": 12, "length_m": 28.0}],
    "pois": [{"id": "partener-red-bull", "name": "Red Bull", "category": "activation", "x": 150.7, "y": 350.8,
              "zone_id": "perimetru", "brand": "Red Bull", "legend": "U", "legend_section": "Parteneri"}],
    "poi_categories": [{"id": "food", "label": "Mâncare", "count": 53}]
  },
  "lineup": [{"performance_id": "asap-rocky", "artist_id": "asap-rocky", "name": "A$AP Rocky",
              "zone_id": "arena", "start_t": 25200, "end_t": 30600, "popularity": 1.0}],
  "scenarios": [{"id": "seara-demo", "name": "Seara demo", "description": "…"}],
  "scenario": "seara-demo",
  "moments": [{"id": "tren", "title": "Val de la tren la Acces rapid Est", "text": "…", "start_t": 6000, "end_t": 8700}],
  "settings": [{"key": "walk_speed", "label": "Viteza de mers", "group": "Mișcare", "type": "number",
                "min": 0.5, "max": 2.0, "step": 0.05, "unit": "m/s", "live": true, "value": 1.15, "help": "…"}],
  "staff_roles": [{"id": "poarta", "name": "Poartă"}, {"id": "securitate", "name": "Securitate"}, {"id": "medical", "name": "Medical"}]
}
```

`hello` mai are două câmpuri despre conexiunea care îl primește, nu despre rulare: `"view_only": true` când conexiunea doar vede simularea și `"pin_control": true` când controlul vine din PIN-ul operatorului. Vezi „Doar vizualizare”, mai jos.

`moments` sunt momentele de urmărit ale scenariului rulat, din `[[moments]]` (vezi `README.md`, „Seara agentului”), în ordinea orelor: `id`, `title` și `text` (o propoziție: la ce să te uiți), `start_t` (când apare primul semn) și `end_t` (când s-a încheiat), în secunde simulate. Un scenariu fără momente trimite o listă goală. Câmpul este opțional: un motor mai vechi nu îl trimite, iar o pagină care nu îl cunoaște îl ignoră.

`hello.run_uid` (adăugat; o pagină veche îl ignoră) este numele opac al rulării, de exemplu `"9f1c0e…"`: 32 de caractere hexazecimale, altul la fiecare rulare nouă, inclusiv după repornirea procesului. Este `run_id` din tabloul operațional trimis la API (`PUT /v1/simulation/operations`, vezi `README.md`, „Tabloul operațional”). Vine din `uuid4`, nu din generatoarele motorului, deci nu schimbă seara. `run_id` numeric rămâne cel de până acum: numără rulările acestui proces, pentru pagină.

`map.pois` sunt punctele de interes din hartă (standuri, toalete, activări ale partenerilor; vezi `map/README.md`): `x`, `y` în metri, `zone_id` este zona care le conține sau id-ul perimetrului pentru promenadă, iar `brand`, `legend` și `legend_section` lipsesc când nu au valoare. `map.poi_categories` dă cele opt categorii în ordinea de afișat (`toilet`, `food`, `drink`, `shop`, `activation`, `attraction`, `service`, `medical`), cu eticheta și numărul de puncte al fiecăreia. Punctele sunt doar pentru afișare: oamenii din simulare nu merg încă la ele. Cine este în jurul unui punct se află cu `inspect` pe o regiune.

`map.queue_sensors` sunt senzorii virtuali de coadă, câte unul la fiecare punct de interes unde lumea stă la rând sau se oprește (`drink`, `food`, `toilet`, `shop`, `activation`, `attraction`; lista este `KINDS` din `engine/queues.py`): `{"id": "senzor-bar-12", "poi_id": "bar-12", "name": "Bar", "category": "drink", "mode": "queue", "x": 310.0, "y": 96.5, "zone_id": "arena", "service_s": 40.0, "appeal": 1.21, "brand"?: "…"}`. `mode` este `queue` (o coadă care e servită: baruri, mâncare, toalete, magazine) sau `interest` (un loc la care lumea se oprește: activări și atracții). Ordinea lor este ordinea rândurilor din `status.sensors.rows`.

`settings[].type` este `number`, `bool` sau `select` (atunci are `options: [{value, label}]`). `live: true` se poate schimba în timpul rulării (`set`); `live: false` se aplică doar la `restart`. `zone.type` este `stage`, `bar`, `stand` sau `attraction`. `node.kind` este `junction`, `gate` sau `entry`.

### Cadrul binar de poziții (implicit de 10 ori pe secundă)

Little-endian. Conține doar oamenii aflați pe hartă: la coadă la o poartă sau în incintă.

| Offset | Tip | Ce este |
| --- | --- | --- |
| 0 | `u8` | `1` (fel de cadru) |
| 1 | `u8` | versiune, `1` |
| 2 | `u16` | steaguri de cadru: bitul 0 = conține și pozițiile raportate de telefon |
| 4 | `u32` | `n`, numărul de oameni |
| 8 | `f64` | `t` |
| 16 | `u32[n]` | id-urile |
| 16 + 4n | `i16[2n]` | `x, y` reale, în decimetri |
| 16 + 8n | `u8[4n]` | `flags, state, zone, dest` pentru fiecare |
| 16 + 12n | `i16[2n]` | doar cu bitul 0: `x, y` raportate de telefon, în decimetri; `x = -32768` dacă nu există |

- `flags`: bit 0 are bilet; bit 1 are aplicația; bit 2 personal; bit 3 marionetă; bit 4 telefonul crede altă zonă decât cea reală; bit 5 dirijat manual; bit 6 telefon real care merge singur (vezi „Telefonul real care merge singur”).
- `state`: `1` la coadă la o poartă, `2` merge, `3` stă într-o zonă, `4` zăbovește pe promenadă, `5` pleacă spre ieșire.
- `zone`: indexul zonei reale (`hello.map.zones[].index`), `255` dacă e pe promenadă sau afară.
- `dest`: indexul zonei spre care merge, `254` ieșire, `253` un punct de pe promenadă, `255` fără țintă.

### `status` (o dată pe secundă reală și imediat după orice comandă)

```json
{
  "type": "status", "run_id": 3, "t": 13500.0,
  "clock": {"running": true, "speed": 72, "effective_speed": 71.6, "iso": "2025-07-12T17:45:00Z", "local": "20:45", "finished": false},
  "mode": "auto",
  "totals": {"people": 6000, "approaching": 2100, "queued": 40, "inside": 2900, "departed": 800, "no_show": 160,
             "ticket_inside": 1700, "promenade_inside": 1200, "devices_inside": 1010, "staff": 24, "puppets": 1,
             "walking": 700, "in_zones": 1900, "lingering": 300, "leaving": 40, "arrivals_5m": 120, "departures_5m": 14, "held": 0},
  "zones": [{"id": "arena", "people": 950, "devices": 330, "phone_devices": 318, "estimate": 909,
             "capacity": 30000, "closed": false, "pull": 1.0, "in_5m": 80, "out_5m": 3, "avg_dwell_s": 1840, "phone_false": 2}],
  "promenade": {"people": 1000, "devices": 350},
  "gates": [{"id": "poarta-vest", "open": true, "queue": 25, "lanes": 3, "base_lanes": 2, "staff": 1, "rate_per_min": 75,
             "in_total": 1800, "out_total": 300, "in_5m": 90, "out_5m": 10, "wait_s": 20}],
  "paths": [{"id": "j-sud--j-arena", "n": 14, "density": 0.04, "speed_factor": 1.0, "closed": false}],
  "now_playing": {"performance_id": "nav", "name": "NAV", "start_t": 15000, "end_t": 18900},
  "next_up": {"performance_id": "lil-tecca", "name": "Lil Tecca", "start_t": 19500, "end_t": 24000},
  "incidents": [{"id": 4, "kind": "network_outage", "label": "Rețea căzută", "until_t": 14000}],
  "publisher": {"enabled": false, "online": true, "phones_offline": false, "queued": 0, "queued_events": 0, "sent_events": 0, "sent_readings": 0, "sent_queue_readings": 0, "sent_devices": 0, "rejected": 0, "errors": 0, "last_error": "", "target": "", "puppet_moves": 0, "operations_enabled": false, "sent_operations": 0, "commands_applied": 0, "commands_refused": 0},
  "events": {"zone_enter": 5100, "zone_exit": 4300, "location": 61000, "approach": 3900, "sensor_readings": 480},
  "phones": {"devices": 2100, "fixes": 410000, "fixes_ignored": 0, "offline_queued": 0},
  "sensors": {"sensors": 155, "queue_sensors": 152, "gate_sensors": 3, "queue": 314, "served": 21500, "abandoned": 1900,
              "longest": {"id": "senzor-bar-12", "wait_s": 1160},
              "kinds": [{"id": "drink", "label": "Băuturi", "mode": "queue", "sensors": 31, "queue": 190, "served": 10900,
                         "served_30m": 1450, "abandoned": 1100, "wait_s": 1160, "max_wait_s": 1293}],
              "rows": [[12, 160, 840, 95, 30, 210, 3, 1]]},
  "consistency": {"ok": true, "checked_t": 13500.0, "checks": [{"id": "conservation", "label": "Oameni: toți sunt undeva", "ok": true, "severity": "error", "detail": "6000 = 2100 pe drum + 40 la coadă + 2900 înăuntru + 800 plecați + 160 nu au venit"}]},
  "watch": null,
  "agent": {"enabled": false}
}
```

- `zones[].people` este adevărul din simulare; `devices` sunt telefoanele cu aplicație aflate cu adevărat în zonă; `phone_devices` sunt telefoanele care au o vizită confirmată în zonă după regulile aplicației (2 minute, două puncte în afară); `estimate` este `phone_devices` împărțit la ponderea aplicației; `phone_false` sunt telefoanele confirmate în zonă fără să fie acolo.
- `sensors` sunt senzorii virtuali din toată incinta (vezi „Senzorii de coadă”, mai jos). Trecerile de la porți rămân în `gates`.
- `mode` este `auto` (scenariul aduce singur oameni și incidente) sau `manual` (sosirile și incidentele din scenariu sunt oprite; cei aflați deja pe hartă își continuă seara).
- `watch` este câmpul `data` al unui `inspect` pentru ținta urmărită (vezi `watch`), reîmprospătat la fiecare `status`.
- Rularea pornește oprită (`clock.running: false`), cu viteza 72; cu `festflow-sim run --start` pornește singură, iar `--speed` dă viteza de pornire. `effective_speed` este viteza obținută de fapt; scade sub `speed` când motorul nu ține pasul.
- `clock.speed` se poate schimba și fără o comandă: scenariul programează schimbări de viteză la ore simulate (`[[clock]]`, vezi `README.md`). Fiecare apare în jurnal, cu `kind: "clock"`.
- `totals.held` sunt oamenii din scenariu a căror sosire este reținută în modul manual. `totals.queued` sunt cei de la cozile de la intrările în complex; cozile de la poarta Arenei țin de `inside`.
- `gates[].lanes` este `base_lanes` (schimbat cu comanda `gate`) plus `staff`, personalul de poartă ajuns la post. `wait_s` este coada împărțită la debit. La o poartă închisă la care stau oameni la coadă, `wait_s` este cât stau ei deja la poarta închisă (de la cea mai târzie dintre clipa închiderii și clipa în care s-a format coada) plus cât ar dura coada dacă poarta s-ar redeschide acum, la debitul pe care îl avea în clipa închiderii: culoarele sau personalul adăugate cât e închisă nu servesc pe nimeni, deci nu schimbă nimic până la redeschidere. La o poartă închisă fără coadă este 0.
- `paths[].density` este în oameni pe metru pătrat, iar `speed_factor` este viteza de mers față de aleea liberă (între 0,1 și 1).
- `consistency.checks[].severity` este `error` sau `warn`. Doar un `error` picat face `consistency.ok` fals; orice `error` picat este un defect al motorului. Verificările sunt descrise în `README.md`.
- `incidents[]` au `id`, `kind`, `label` și, după caz, `until_t` și `zone` (indexul zonei evacuate).
- `publisher.phones_offline` este adevărat cât ține o cădere de rețea simulată: evenimentele telefoanelor așteaptă în coada offline (`phones.offline_queued`, cuprinsă și în `publisher.queued_events`) și pleacă, în ordine, când rețeaua revine. Citirile senzorilor pleacă tot timpul, atât ale celor de la porți, cât și ale celor de coadă.
- `publisher.sent_readings` numără citirile senzorilor de la porți, iar `publisher.sent_queue_readings` pe ale senzorilor de coadă (`POST /v1/queue-readings`); cele de coadă care așteaptă intră în `publisher.queued`. Un senzor de coadă trimite cam la 30 de secunde simulate, imediat ce coada lui s-a schimbat cu cel puțin 3 oameni față de ultima citire trimisă și doar la 2 minute simulate cât coada rămâne goală. Pleacă cel mult o cerere pe secundă reală, cu cel mult 500 de citiri; când așteaptă mai multe, rămâne doar cea mai nouă a fiecărui senzor. Dacă API-ul nu are încă adresa (404), `last_error` o spune o singură dată, restul publicării merge mai departe și adresa se reîncearcă la 30 de secunde reale.
- `in_5m`, `out_5m`, `arrivals_5m` și `departures_5m` acoperă ultimele cinci minute simulate întregi plus minutul în curs.
- Marionetele sunt telefoane, nu oameni: intră la `zones[].devices`, `phone_devices` și `phone_false`, dar nu la `people`.
- Marionetele declarate în scenariu (`[[puppets]]`, vezi `README.md`) sunt pe hartă de la începutul rulării, cu eticheta lor, ca și cum ar fi fost adăugate cu `puppet` `add` la 17:00.
- `publisher.operations_enabled` (adăugat) este adevărat când simulatorul trimite tabloul operațional (`festflow-sim run --publish --operations` sau `FESTFLOW_OPERATIONS=1`), iar `publisher.sent_operations` (adăugat) numără tablourile primite de API. Un tablou refuzat cu 422 crește `publisher.rejected` și apare în `log` ca `error` cu `kind: "operations"` și mesajul serverului; un API fără adresă (404) este spus o singură dată în `last_error`. Fără opțiune, `operations_enabled` este fals, `sent_operations` rămâne 0 și nu pleacă nicio cerere spre `/v1/simulation/operations`.
- `publisher.commands_applied` și `publisher.commands_refused` (adăugate) numără comenzile din coada backend-ului (`GET /v1/simulation/commands`, vezi „Coada de comenzi” în `README.md`) pe care simulatorul le-a aplicat, respectiv refuzat, de la pornirea procesului. Fiecare comandă se numără o singură dată, oricâte ori ar veni din coadă. Coada se citește doar cu `--operations`; fără opțiune, ambele rămân 0 și nu pleacă nicio cerere spre `/v1/simulation/commands`. Fiecare comandă aplicată sau refuzată este o intrare în `log`, `info` sau `warn`, cu `kind: "agent"` sau `kind: "human"`, după cine a emis-o; problemele de transport (un rezultat respins cu 409 sau 422, o seară golită pe backend) sunt intrări `error` sau `warn` cu `kind: "publisher"`. Niciuna nu numește un angajat. Pagina nu are nevoie de un mesaj nou: o comandă din coadă care schimbă dispecerul trimite și mesajul `settings`, ca un `set` din pagină.
- Cu `--publish`, marionetele rulării curente se mută și din panoul FestFlow: simulatorul citește `GET /v1/simulation/puppets` de cinci ori pe secundă și, când `sequence` a unei marionete crește, o mută la țintă, ca un `puppet` `move`. Pagina vede mutarea în cadre și în `inspect`, fără un mesaj nou. `publisher.puppet_moves` numără mutările venite așa.
- Tot cu `--publish`, telefoanele reale ale echipei, pe care puntea de pe Mac le înregistrează în API ca marionete cu eticheta „iPhone …”, apar aici ca marionete: aceleași cadre, același `inspect` (`role: "puppet"`, `device_id` al telefonului, `app: false`). Sunt doar un semn pe hartă: simulatorul nu le înregistrează, nu trimite evenimente pentru ele și nu le numără la oameni sau la telefoane; telefonul real raportează singur. Un `puppet` `move` pe una trimite ținta la `POST /v1/simulation/puppets/{device_id}/move`, iar o țintă schimbată în API o mută aici. Apar când API-ul le listează și dispar când nu le mai listează; `puppet` `remove` pe una este refuzat. Un `puppet` `notify` pe una cere telefonului o notificare de la activarea cea mai apropiată de locul în care se află: simulatorul trimite `POST /v1/simulation/puppets/{device_id}/notify`, fără corp și cu același token, pe firul marionetelor (bucla motorului nu așteaptă rețeaua); API-ul crește `notify_sequence`, iar puntea de pe Mac, care urmărește contorul, afișează notificarea pe telefon. Rezultatul vine ca intrare în `log` cu `kind: "notify"`: `info` „iPhone 1: am cerut o notificare de activare” sau `error` dacă API-ul răspunde 404 (backend neactualizat ori telefonul nu mai este marionetă) sau nu răspunde. Pagina o arată și ca mesaj scurt celui care a apăsat butonul.
- `agent` (adăugat) este ce arată fila „Agent”: legătura cu backend-ul, starea agentului de pe backend, comenzile din coadă aplicate în rulare și scorul din tabloul operațional. Vezi „Agentul de operațiuni: `status.agent`”, mai jos.
- Senzorul de la poarta Arenei numără și personalul care trece; cei de la intrările în complex numără doar vizitatori, pentru că personalul nu iese din incintă.

### `inspect` (răspuns la comanda `inspect`)

`{"type": "inspect", "req": 7, "target": {…}, "data": {…}}`; `data` depinde de țintă:

- **agent**: `{"kind": "agent", "id": 812, "role": "visitor"|"staff"|"puppet", "staff_role": "securitate", "label": "…", "ticket": true, "app": true, "device_id": "uuid", "group_id": 301, "group_size": 3, "wave_id": null, "state": 3, "state_label": "stă în zonă", "zone_id": "arena", "dest": "arena"|"exit"|"promenade"|null, "pos": [x, y], "reported": [x, y]|null, "gps_error_m": 7.2, "accuracy_m": 9, "speed_mps": 1.1, "profile": "punctual"|"late"|"night_owl"|"early_leaver", "favorites": [{"artist_id": "nav", "name": "NAV", "start_t": 15000}], "arrived_t": 9000, "leave_t": 31000, "next_decision_t": 14200, "activity": "La Nibiru Arena pentru NAV, până la 22:25", "route": [[x, y], …], "phone": {"zone_id": "arena", "candidate_zone_id": null, "candidate_since_t": null, "in_perimeter": true, "events_sent": 41}, "visits": [{"zone_id": "beraria", "enter_t": 9500, "exit_t": 11000}], "history": [{"t": 9000, "text": "A intrat pe la Acces rapid Vest"}], "manual": false, "external": false, "autowalk": null}`. `external` este `true` pentru marcajul unui telefon real, iar `autowalk` este completat doar pentru el (vezi „Telefonul real care merge singur”)
- **group**: `{"kind": "group", "id": 301, "size": 3, "ticket": true, "members": [id, …], "activity": "…", "favorites": […], "centroid": [x, y], "spread_m": 12.0, "wave_id": null}`
- **wave**: `{"kind": "wave", "id": 2, "label": "Val manual 2", "created_t": 12000, "count": 300, "inside": 260, "departed": 0, "members_sample": [id, …], "by_zone": {"arena": 120, "promenade": 140}}`
- **zone**: rândul din `status.zones` plus `{"kind": "zone", "name": "…", "type": "…", "requires_ticket": true, "ticket_people": 900, "promenade_people": 50, "staff": 2, "by_state": {"walking": 30, "dwelling": 920}, "top_next": [{"dest": "beraria", "n": 12}], "sample": [id, …], "visits_total": 2400, "series": {"step_s": 60, "t0": 0, "people": […], "phone_devices": […]}}`
- **gate**: rândul din `status.gates` plus `{"kind": "gate", "name": "…", "sensor_id": "…", "staff": [id, …], "queue_sample": [id, …], "series": {"step_s": 60, "t0": 0, "in": […], "out": […], "queue": […]}}`
- **path**: rândul din `status.paths` plus `{"kind": "path", "from": "…", "to": "…", "type": "…", "width_m": 12, "length_m": 28.0, "sample": [id, …]}`
- **region**: `{"kind": "region", "x": 300, "y": 200, "r": 40, "people": 85, "ticket": 60, "promenade": 25, "devices": 30, "staff": 1, "by_state": {…}, "by_zone": {"promenade": 80, "arena": 5}, "sample": [id, …]}`

Precizări pentru `inspect`:

- Un om care este încă pe drum (`state: 0`) sau a plecat (`state: 6`) are `pos: null` și `route: []`. Pe drum are în plus `arrive_t` și `gate_id`; plecat are `gone_t`.
- `phone` există doar dacă `app` este adevărat. Personalul are `staff_role`, `at_post` și `post` (id-ul porții sau al zonei, `"promenade"` pentru un punct de pe alei, `null` pentru patrulă).
- Cheile din `by_state` sunt `queued`, `walking`, `dwelling`, `lingering` și `leaving`; lipsesc cele cu zero.
- Grupul are și `on_map`, `dest`, `profile`, `arrive_t`, `leave_t`, `gate_id`. Valul are și `queued` și `approaching`. Zona are și `staff_ids` și `queue` (coada de la poarta ei). Poarta are `staff_ids`, `zone_id` și `sensor` (`window_s`, `window_in`, `window_out`, `sent_in`, `sent_out`). Regiunea are și `puppets`.
- Seriile din `inspect` au `t0: 60`, ca la `series`.

### `series` (răspuns la `series`)

`{"type": "series", "req": 9, "step_s": 60, "t0": 60, "keys": ["inside", "ticket_inside", "promenade_inside", "arrivals", "departures", "queued", "approaching", "zone:arena", "phone:arena", …], "data": {"inside": [0, 3, 9, …], …}}`. Un punct pe minut simulat; primul este la `t0`. `arrivals` și `departures` sunt pe minut; restul sunt valori de moment. `zone:<id>` este numărul real de oameni din zonă, `phone:<id>` este `phone_devices`. Pentru fiecare poartă există și `gate_in:<id>` și `gate_out:<id>` (cumulate) și `queue:<id>`.

### `log` (când apar intrări noi)

`{"type": "log", "entries": [{"seq": 41, "t": 12000, "level": "info"|"warn"|"error", "kind": "wave"|"gate"|"zone"|"path"|"incident"|"clock"|"settings"|"consistency"|"staff"|"manual"|"lineup"|"publisher"|"notify"|"operations"|"agent"|"human", "text": "Val de 300 de oameni la Acces rapid Vest"}]}`. La conectare vin ultimele 200.

### `settings` (după orice `set`)

`{"type": "settings", "values": {"walk_speed": 1.2, …}}`

### `error`

`{"type": "error", "req": 7, "message": "…"}`: comanda nu a fost aplicată.

## De la pagină

Fiecare comandă este JSON cu `cmd` și, opțional, `req` (un număr întors în răspuns). O comandă reușită fără răspuns propriu primește `{"type": "ok", "req": 7, "result": {…}}` și un `status` nou. O comandă refuzată primește `error` și nu schimbă nimic, nici măcar câmpurile ei valide.

| `cmd` | Câmpuri | Ce face |
| --- | --- | --- |
| `clock` | `running?: bool`, `speed?: number` (0.1–3600) | Pornește, oprește, schimbă viteza |
| `step` | `seconds: number` | Avansează simularea oprită cu atâtea secunde simulate |
| `set` | `key`, `value` | Schimbă o setare cu `live: true` |
| `restart` | `scenario?: string`, `settings?: {key: value}` | Pornește o rulare nouă, oprită, de la ora 17:00. Setările lipsă iau valorile scenariului. Toți cei conectați primesc un `hello` nou |
| `mode` | `mode: "auto"` sau `"manual"` | Vezi `status.mode` |
| `wave` | `count` (1–5000), `gate?: id` sau `at?: [x, y]`, `ticket_share?` (0–1), `app_share?` (0–1), `dest?: zone id`, `spread_s?` (pe cât timp se întind sosirile), `lead_s?` (0–7200, implicit 0: peste cât timp încep să sosească), `stay_min?`, `label?` | Adaugă un val de oameni la o poartă a complexului (intră prin coadă) sau direct în incintă: un `at` aflat într-o zonă îi pune în zonă, altul îi pune pe cea mai apropiată alee. Cu `lead_s`, valul este anunțat dinainte (un tren aflat la 20 de minute): oamenii sosesc între `lead_s` și `lead_s + spread_s` secunde de acum, iar până atunci sunt pe drum (`totals.approaching`), iar telefoanele celor cu bilet și aplicație trimit `approach` ca restul publicului. `lead_s` merge doar cu o poartă; cu `at` sau cu o zonă, comanda este refuzată („lead_s se folosește doar cu o poartă”). `result: {"wave_id": 2}` |
| `gate` | `id`, `open?: bool`, `lanes?: int` (1–40) | Închide, deschide sau schimbă numărul de culoare de bază ale unei porți. La o intrare închisă, coada pleacă spre cealaltă intrare; la poarta Arenei închisă nu mai stă nimeni la coadă |
| `zone` | `id`, `closed?: bool`, `capacity?: int`, `pull?: number` (0–5) | Închide o zonă (nimeni nu mai intră), îi schimbă capacitatea sau atracția. Cine găsește zona plină sau închisă își schimbă planul, nu așteaptă |
| `path` | `id`, `closed: bool` | Închide sau deschide o alee; rutele o ocolesc |
| `incident` | `kind`: `network_outage` (`duration_s`), `artist_delay` (`performance_id`, `delay_s`), `evacuate` (`zone_id`), `arrival_delay` (`delay_s`, întârzie pe cei aflați pe drum), `clear` (`id`) | Injectează sau încheie un incident. La `artist_delay`, concertul se mută cu `delay_s` și își păstrează durata; fiecare concert de după el se mută doar cât să nu înceapă înainte de sfârșitul celui dinainte, fără pauză adăugată, deci o pauză din program absoarbe întârzierea. Niciun concert nu se termină după închidere (06:00): cel care nu mai încape se scurtează. Dacă un concert ar rămâne cu mai puțin decât `min(durata lui, 10 minute)`, comanda este refuzată și nu schimbă nimic („întârzierea ar lăsa IAN fără timp până la închidere”) |
| `direct` (doar vizitatori) | `target`: `{"agents": [id]}`, `{"group": id}`, `{"wave": id}`, `{"zone": id}`, `{"region": {"x", "y", "r"}}` sau `{"all": true}`; `action`: `goto` (`zone: id` sau `at: [x, y]`), `leave`, `release` | Dirijează oameni: îi trimite într-o zonă sau într-un punct de pe promenadă, îi scoate din incintă (pe la o poartă deschisă; dacă toate sunt închise, așteaptă la poarta lor) sau îi lasă din nou să decidă singuri. `result: {"affected": 42}` |
| `puppet` | `action`: `add` (`at: [x, y]`, `ticket?: bool`, `label?`), `move` (`id`, `at: [x, y]`), `remove` (`id`), `auto` (`id`, `on: bool`), `notify` (`id`) | Marioneta: un telefon mutat cu mouse-ul. `move` se poate trimite des, în timpul tragerii; primește `ok`, dar nu și un `status` nou. `result: {"id": 9001}`. `auto` pornește sau oprește mersul automat al unui telefon real și este refuzat pentru o marionetă obișnuită; `result: {"id": 9001, "autowalk": {…}}`. `notify` cere o notificare de activare pe un telefon real (vezi mai sus, la telefoanele reale ale echipei): `result: {"id": 9001}` spune doar că cererea a fost primită, iar rezultatul vine în `log`. Este refuzat pentru o marionetă obișnuită sau alt om („Doar telefoanele reale primesc notificări.”), fără `--publish` și în modul doar vizualizare |
| `staff` | `action`: `add` (`role`, `count?`, `gate?: id` sau `zone?: id` sau `at?: [x, y]`), `dispatch` (`ids: [id]`, `gate?` sau `zone?` sau `at?`), `remove` (`ids`) | Personal: adaugă, trimite la un post, scoate. Personalul de la o poartă îi dă culoare în plus. Un id repetat în `ids` este refuzat („id repetat”), la `dispatch`, `remove` și `release` |
| `stand` | `id` (un senzor de coadă, de exemplu `senzor-bar-12`), `open?: bool`, `servers?: int` (1–40) | Închide sau deschide un stand, ori schimbă câți oameni servește deodată. Cei aflați la coada unui stand închis renunță. `result: {"id", "open", "servers"}` |
| `inspect` | `target`: `{"agent": id}`, `{"group": id}`, `{"wave": id}`, `{"zone": id}`, `{"gate": id}`, `{"path": id}` sau `{"region": {"x", "y", "r"}}` | Întoarce un `inspect` |
| `watch` | `target` ca la `inspect`, sau `null` | Ținta apare în `status.watch` la fiecare `status` |
| `series` | `keys?: [string]` | Întoarce un `series` (fără `keys`: toate) |
| `subscribe` | `fps?: number` (1–30), `reported?: bool` | Ritmul cadrelor și dacă includ pozițiile raportate de telefon |

## Senzorii de coadă

Unitatea reală din `sensors/` are două moduri. În modul poartă numără trecerile, cu sensul lor: asta fac deja senzorii de la porți (`status.gates[].in_total`, `out_total`, `in_5m`, `out_5m`, trimise la API ca citiri). În modul coadă la bar numără oamenii de la rând, pe cei serviți și estimează așteptarea. `status.sensors` este acest al doilea mod, pus la fiecare stand din incintă.

- `sensors` este numărul tuturor senzorilor virtuali: `queue_sensors` de coadă plus `gate_sensors` de la porți.
- `queue`, `served`, `abandoned`: oameni aflați acum la cozi, serviți de la începutul serii și cei care au renunțat (au găsit coada prea lungă sau standul s-a închis). `longest` este coada cu cea mai lungă așteptare de acum, sau `null` când nu așteaptă nimeni.
- `kinds[]`: aceleași cifre pe fiecare fel de stand, în ordinea din `KINDS`; un fel fără niciun punct pe hartă lipsește. `served_30m` sunt cei serviți în ultimele 30 de minute simulate, `wait_s` cea mai lungă așteptare de acum, `max_wait_s` cea mai lungă din toată seara.
- `rows[i]` este senzorul `hello.map.queue_sensors[i]`: `[queue, wait_s, served, served_30m, abandoned, nearby, servers, open]`. `nearby` sunt vizitatorii din incintă pentru care acest stand este cel mai apropiat de felul lui; `open` este `1` sau `0` (standul e închis de operator sau zona lui e închisă).
- Pentru activări și atracții (`mode: "interest"`), interesul este `served_30m`: câți oameni s-au oprit în ultimele 30 de minute, de citit lângă `nearby`.
- `wait_s` este `queue × service_s ÷ servers`, ca la unitatea reală.

Cozile sunt un strat peste seară, nu o parte din ea: oamenii de pe hartă nu merg la stand. La fiecare 30 de secunde simulate, sosirile unui stand se trag din oamenii din jurul lui, cu un generator propriu, deci aceeași sămânță dă aceeași seară cu sau fără cozi. Contractul nu are încă o citire de coadă, deci aceste cifre nu se trimit la API.

## Telefonul real care merge singur

Un iPhone real, listat de API, este pe hartă un marcaj de marionetă (`flags` bit 3, `inspect.external: true`). Mersul automat îl trage în locul mouse-ului: marcajul își alege țintele ca un vizitator, iar evenimentele pleacă tot de la telefon. Regulile sunt în `README.md`, „Telefonul real care merge singur”.

- **Comanda:** `{"cmd": "puppet", "action": "auto", "id": 9001, "on": true}`. Implicit este oprit, pe fiecare telefon în parte. Pentru o marionetă obișnuită sau pentru alt om comanda este refuzată cu `error`.
- **`flags` bit 6** (valoarea 64) este pus cât timp telefonul merge singur.
- **`inspect.autowalk`**, doar la un telefon real; `null` în rest:

```json
{"on": true, "stopped": null, "activity": "La Nibiru Arena pentru NAV, până la 22:25",
 "zone_id": "arena", "until_t": 19512.4, "ticket": true, "stops": 5,
 "favorites": [{"artist_id": "nav", "name": "NAV", "start_t": 15000, "end_t": 19500}]}
```

- `on`: merge singur acum. `stopped`: de ce s-a oprit ultima dată (`"tras cu mouse-ul"`, `"oprit din camera de control"`, `"seara s-a încheiat: a ajuns la ieșire"`), `null` cât merge sau dacă nu a mers niciodată.
- `activity` și `zone_id`: ținta de acum (`zone_id` lipsește la o plimbare pe promenadă). `until_t`: când se încheie oprirea de acum; `null` cât este pe drum.
- `ticket`: tratat ca telefon cu bilet, adică are cel puțin un favorit. `favorites`: artiștii aleși în aplicație care cântă în seara aceasta. `stops`: câte opriri în zone a făcut.
- La un telefon real care merge singur, câmpurile obișnuite `activity`, `dest` și `favorites` din `inspect` arată aceleași lucruri.
- O mutare cu `puppet move`, din camera de control sau din panoul web, oprește mersul: `on` devine `false`, iar `stopped` spune de ce. Pornește din nou doar cu `auto`.
- Setarea `autowalk_stop_wall_s` este timpul real minim al unei opriri.

Toate câmpurile sunt opționale pentru pagină: un motor mai vechi nu le trimite, iar o pagină mai veche le ignoră.

## Dispecerul automat și provocările

Simulatorul poate muta singur personalul acolo unde este nevoie. Operatorul îi dă provocări (o urgență medicală, un val la o poartă, personal mai puțin), iar dispecerul găsește răspunsul: cine merge unde, de unde îl ia și ce rămâne descoperit. Tot ce urmează se adaugă la mesajele de mai sus; un câmp care lipsește înseamnă că motorul nu are încă funcția.

### Pornire și reguli

- Dispecerul se pornește și se oprește cu setarea `dispatcher` (`set`, `type: "bool"`, `live: true`). Pragurile lui sunt tot setări, în grupul „Dispecer”, deci apar singure în lista de setări.
- Personalul trimis de mână (`staff dispatch`) rămâne fixat (`pinned`): dispecerul nu îl mută până la `staff release`.
- Comenzi noi:

| `cmd` | Câmpuri | Ce face |
| --- | --- | --- |
| `challenge` | `kind` și câmpurile din `hello.challenges[]` pentru acel fel | Pornește o provocare. `result: {"challenge_id": 3}` |
| `challenge_clear` | `id` | Închide de mână o provocare deschisă: starea devine `resolved`, cu `text: "închisă de operator"`, iar cei care răspundeau se întorc la posturile lor. Nu intră în `score.challenges_resolved` și nici în `avg_response_s`, ci în `score.challenges_cleared`. O poartă blocată se redeschide. O provocare deja încheiată primește `error` |
| `staff` | `action: "release"`, `ids: [id]` | Scoate fixarea: dispecerul poate muta din nou acei oameni |
| `staff_send` | `role` (`poarta`, `securitate`, `medical`), `count` (1–20), `to: {kind, id}`, opțional `from: {kind, id}`, `order` (un id nou, orice text) | Ordin pentru personal: trimite `count` oameni din acel rol la un loc și îi fixează acolo până la `staff_free`. Totul sau nimic: un ordin refuzat nu schimbă nimic. `result: {"moved": 2, "order": "…"}`. Vezi „Ordine pentru personal”, mai jos |
| `staff_free` | `order` | Eliberează oamenii pe care ordinul îi mai ține. `result: {"released": 2}` |
| `notify` | `audience` (exact una dintre `{"zone": id}`, `{"stand": "senzor-…"}`, `{"gate": id}`, `{"region": {x, y, r}}`, `{"all": true}`), opțional `suggest` (`{"zone": id}` sau `{"stand": "senzor-…"}`), `share` (0–1), `text` (cel mult 180 de caractere) | Notificare către vizitatorii cu aplicația din acel loc. Cu `suggest`, o parte dintre grupurile atinse își schimbă planul și merg în zona propusă. `result: {"notification_id": 3, "notified": 240, "groups": 31, "reacted": 84}`. Vezi „Notificări către vizitatori”, mai jos |

### Ordine pentru personal

`staff dispatch` mută oameni aleși unul câte unul. `staff_send` spune doar rolul și numărul, pentru cine nu vede oamenii (agentul de operațiuni, prin coada de comenzi a API-ului); motorul îi alege.

- **Locuri.** `to` și `from` sunt `{"kind": "gate" | "zone" | "path" | "incident", "id": …}`: o poartă, o zonă, o alee (postul este mijlocul ei) sau o provocare activă la care se răspunde cu oameni (`incident-<id>`, doar ca destinație; oamenii devin cei care răspund la ea). La porți și pe alei merg `poarta` și `securitate`; într-o zonă poate aștepta și un medic.
- **Fără `from`** se iau doar oamenii liberi din acel rol: nefixați, fără provocare, aflați în patrulare sau ajunși la un post peste ce cere nevoia lui (cei fixați și rolurile preferate de nevoie o acoperă primii; cine e pe drum nu e liber). Aceeași regulă dă `staffing.free`.
- **Cu `from`** se iau doar oamenii din acel rol care au postul acolo: întâi cei nefixați, apoi cei ținuți acolo de un ordin mai vechi (trec la ordinul nou). Cei fixați de mână din camera de control nu se iau niciodată. Dintr-o poartă deschisă cu așteptarea peste țintă nu pleacă nimeni.
- **Cine pleacă.** Dintre cei care pot fi luați, cei care ajung cel mai repede, apoi id-ul cel mai mic. Nu se trage niciun număr la întâmplare.
- **Când se termină fixarea.** La `staff_free`; când se încheie provocarea la care i-a trimis ordinul (pleacă spre postul lor); când omul iese din tură; când camera de control îl trimite sau îl eliberează de mână; la sfârșitul serii. După `staff_free`, cu dispecerul pornit oamenii rămân pe loc și îi mută el la următorul ciclu, dacă e cazul; cu dispecerul oprit pleacă imediat spre postul lor de bază.
- **Scor.** Fiecare om trimis numără o mutare în `score.moves`.

### Notificări către vizitatori

`notify` este notificarea trimisă vizitatorilor simulați; `puppet` `notify` rămâne notificarea de activare cerută pe un telefon real.

- **Cine este atins.** Vizitatorii cu aplicația (nu personalul, nu marionetele) aflați în `audience`: într-o zonă; în raza unui stand (raza felului lui de stand); la o intrare în complex (la coadă sau pe drum, cu sosirea în cel mult 30 de minute); într-o regiune; oriunde în incintă. `notified` numără telefoanele.
- **Fără `suggest`** notificarea este doar o informare: telefoanele se numără, nimeni nu își schimbă planul și nu se trage niciun număr la întâmplare.
- **Cu `suggest`**, pentru fiecare grup atins (în ordinea id-urilor) se trage un număr din generatorul notificărilor, separat de al serii; sub `share` (implicit 0,35), grupul vrea să meargă. Merge doar dacă poate: nimeni din el nu este dirijat de mână, nu pleacă acasă, zona îl primește (deschisă, cu loc, cu bilet unde se cere), nu este deja acolo și nu ține de un concert (un grup cu bilet al cărui favorit cântă acum sau începe în cel mult 30 de minute). Un stand propus înseamnă zona lui; un stand de pe promenadă nu se poate propune.
- **Reacția.** Grupul pleacă tot spre zona propusă, ca oameni liberi: nu sunt marcați ca dirijați, iar după vizită hotărăsc din nou singuri. Fiecare primește în istoric „Notificare: merge la …”.
- **Jurnal.** O intrare `kind: "notify"`: „Notificare către 240 telefoane (Berăria Nibiru): 31 grupuri (84 oameni) pleacă spre Food Corner — „…””.
- **Refuzuri**, fără nicio schimbare: `unknown_place` (zonă, stand sau poartă care nu există), `unsupported_place` (Poarta Arenei; propunerea egală cu locul celor anunțați; un stand de pe promenadă propus; o intrare propusă, sau orice propunere pentru cei de la o intrare: mutarea între intrări nu este construită), `conflict` (zona propusă este închisă sau plină), `out_of_range` (`share`), `finished`, altfel `invalid_command`.
- **Ce nu face încă.** Nu mută oamenii de la o intrare la alta și nu scurtează pe loc cozile standurilor din locul de unde pleacă oamenii; coada unui stand urmează singură mulțimea din jurul lui, în minutele următoare.

Partea de grupuri care reacționează este o presupunere a simulării, nu o cifră măsurată.

Un refuz vine ca `error`, cu un text care spune locul, rolul și numerele, niciodată un om. În motor, eroarea are și un cod stabil (`CommandError.code`), pe care îl citește coada de comenzi:

| Cod | Când |
| --- | --- |
| `invalid_command` | Câmp lipsă sau greșit, `order` deja folosit, plecarea egală cu destinația; și orice refuz al celorlalte comenzi |
| `out_of_range` | `count` în afara 1–20 |
| `unknown_place` | Loc care nu există sau provocare încheiată |
| `unsupported_place` | Un stand; o provocare ca plecare; o provocare la care nu se răspunde cu oameni (de exemplu un val la poartă: personalul merge la poartă); un rol pe care locul nu îl primește |
| `no_staff_available` | Mai puțini oameni care pot fi luați decât `count` |
| `unreachable` | Oameni sunt, dar drumul până acolo este închis |
| `post_locked` | Plecare dintr-o poartă cu așteptarea peste țintă |
| `conflict` | Provocarea are deja destui oameni |
| `nothing_to_release` | `staff_free` pe un ordin care nu mai ține pe nimeni sau nu a existat |
| `finished` | După sfârșitul serii |

### `hello.challenges`

Felurile de provocări și câmpurile fiecăruia, ca pagina să poată construi formularele fără să le știe dinainte:

```json
"challenges": [
  {"kind": "medical", "label": "Urgență medicală", "description": "…",
   "fields": [
     {"key": "place", "label": "Unde", "type": "place", "required": true},
     {"key": "severity", "label": "Gravitate", "type": "number", "min": 1, "max": 3, "step": 1, "default": 1}
   ]}
]
```

`fields[].type` este `number` (cu `min`, `max`, `step`, `default`, opțional `unit`), `bool`, `select` (cu `options: [{value, label}]`), `zone` (id de zonă), `gate` (id de poartă; cu `site_only: true` se acceptă doar intrările în complex, nu Poarta Arenei) sau `place`. Un câmp `place` se trimite ca unul dintre `zone: id`, `gate: id` sau `at: [x, y]`, alese de operator pe hartă, la fel ca la `staff add`. Celelalte câmpuri se trimit cu cheia lor: `{"cmd": "challenge", "kind": "medical", "zone": "arena", "severity": 2}`.

### `status.staffing`

```json
"staffing": {
  "auto": true,
  "free": {"poarta": 3, "securitate": 5, "medical": 2},
  "orders": [{"order": "4f0c…", "t": 12000, "to": {"kind": "gate", "id": "poarta-vest"}, "role": "securitate", "pinned": 2}],
  "staff": [{"id": 812, "role": "poarta", "label": "Poartă 3", "state": "post", "pinned": false, "order": null,
             "post": {"kind": "gate", "id": "poarta-vest", "at": [0, 432]}, "task": "La post: Acces rapid Vest",
             "need_id": "gate:poarta-vest", "challenge_id": null, "eta_s": null}],
  "needs": [{"id": "gate:poarta-vest", "kind": "gate", "ref": "poarta-vest", "label": "Coadă la Acces rapid Vest",
             "required": 4, "present": 2, "en_route": 1, "shortfall": 1, "severity": 0.7, "since_t": 12000,
             "detail": "coadă 180, așteptare 4 min", "x": 0, "y": 432}],
  "decisions": [{"seq": 14, "t": 12030, "text": "Trimit Poartă 5 de la Poarta Arenei la Acces rapid Vest: coadă de 4 min",
                 "staff_ids": [815], "need_id": "gate:poarta-vest"}],
  "score": {"coverage": 0.92, "needs_open": 1, "staff_shortfall": 1, "challenges_open": 1, "challenges_resolved": 3,
            "challenges_failed": 0, "challenges_cleared": 0, "moves": 14,
            "avg_response_s": 95, "max_gate_wait_s": 240, "uncovered_staff_minutes": 12.5,
            "gate_diverted_person_minutes": 0.0}
}
```

- `staff[].state` este `post` (la post), `moving` (în drum spre post), `patrol` (patrulează), `responding` (în drum spre o provocare) sau `working` (lucrează la o provocare). `post.kind` este `gate`, `zone`, `point` sau `patrol`; `post.id` lipsește la `point` și `patrol`. `post.at` este locul postului pe hartă (poarta, centrul zonei sau punctul de pe alee) și lipsește doar la `patrol`. `challenge_id` este provocarea la care răspunde omul, altfel `null`. `need_id` este nevoia pe care o acoperă, dacă există. Pozițiile vin din cadrul binar, după `id`.
- `needs[]` sunt locurile unde este nevoie de personal acum, ordonate după `severity` (0–1). Câți oameni cere fiecare (`required`) se recalculează la 30 de secunde simulate; câți sunt acolo și câți sunt pe drum (`present`, `en_route`, `shortfall`) se numără în clipa mesajului, deci se potrivesc mereu cu `gates[].staff` și cu `staff[]`. La fel `score.coverage`, `needs_open` și `staff_shortfall`. `kind` este `gate`, `zone`, `path`, `medical` sau `security`; `ref` este id-ul porții, al zonei sau al aleii, ori `challenge:<id>`. `shortfall` este `required − present − en_route`, niciodată sub zero. `x`, `y` dau locul nevoii pe hartă: poarta, centrul zonei, mijlocul aleii sau locul provocării.
- `free` (adăugat) spune câți oameni din fiecare rol sunt liberi acum, după regula de la „Ordine pentru personal”. `orders[]` (adăugat) sunt ordinele care mai țin pe cineva, cele mai vechi întâi, doar cu numere: `pinned` este câți oameni mai ține. `staff[].order` (adăugat) este ordinul care îl ține pe om, altfel `null`. O pagină veche le ignoră.
- `decisions[]` sunt ultimele hotărâri ale dispecerului, cele mai noi la sfârșit; apar și în jurnal, cu `kind: "dispatcher"`.
- `score.coverage` este partea de nevoi acoperite (1 când nu lipsește nimeni). `uncovered_staff_minutes` adună, de la începutul rulării, minutele simulate în care a lipsit câte un om. `max_gate_wait_s` este cea mai lungă `gates[].wait_s` văzută la ciclurile de 30 de secunde, deci numără și așteptarea la o poartă închisă cu coadă. `gate_diverted_person_minutes` (adăugat, cumulat) adună, pentru fiecare om trimis spre altă intrare pentru că a lui s-a închis (cei de la coada ei în clipa închiderii și cei care ajung la ea cât e închisă), minutele dintre clipa trimiterii și noua lui oră de sosire; o pagină veche îl ignoră.

### `status.challenges`

```json
"challenges": [{"id": 3, "kind": "medical", "label": "Urgență medicală la Nibiru Arena", "state": "responding",
                "x": 300, "y": 110, "zone_id": "arena", "started_t": 12000, "deadline_t": 12240,
                "required": 2, "present": 0, "responders": [840, 841], "response_s": null,
                "resolved_t": null, "progress": 0.0, "text": "2 medici pe drum, primul ajunge în 70 s"}]
```

`state` este `open` (nimeni trimis), `responding` (personal pe drum), `working` (personalul a ajuns și lucrează; `progress` urcă de la 0 la 1), `resolved` sau `failed`. Regulile după care se pierde un incident (`medical`, `security`):

- la `deadline_t` nu este nimeni la fața locului și nici nu a fost: „nimeni nu a ajuns la timp”;
- cineva a lucrat la el, dar a rămas fără nimeni la fața locului (omul a fost scos, trimis în altă parte sau a ieșit din tură): starea revine la `responding` sau `open`, `deadline_t` devine clipa aceea plus termenul din setări, iar dacă până atunci nu ajunge nimeni, incidentul este pierdut cu textul „abandonată: … min fără nimeni la fața locului”. Dacă ajunge cineva, lucrul continuă de unde a rămas;
- la sfârșitul rulării (`clock.end_t`), orice provocare încă deschisă se încheie ca `failed`, cu textul „seara s-a încheiat înainte să fie rezolvată”, și intră în `challenges_failed`. O poartă blocată se redeschide atunci și se judecă după regula ei. `x`, `y` dau locul de pe hartă; `zone_id` și `gate_id` apar după caz. Provocările încheiate rămân în listă zece minute simulate. Intrările din jurnal au `kind: "challenge"`.

### Precizări, după implementare

- **Setările dispecerului** (toate `live`, grupul „Dispecer”): `dispatcher`, `disp_gate_wait_s`, `disp_gate_min`, `disp_people_per_guard`, `disp_path_density`, `disp_min_stay_s`, `disp_medical_deadline_s`, `disp_security_deadline_s`, `disp_fail_wait_s`. Schimbarea oricăreia face dispecerul să se uite la nevoi pe loc, nu la următorul ciclu de 30 de secunde.
- **`score`** are în plus `staff_shortfall` (câți oameni lipsesc acum, fără cei aflați pe drum), `moves` (câte mutări a hotărât dispecerul) și `challenges_cleared` (provocări închise de mână). `needs_open` numără nevoile la care `required > present`. `avg_response_s` este `null` până răspunde cineva la o provocare.
- **`needs[]`** conține doar nevoile cu `required > 0`. Nevoile unei porți țin cont și de sosirile așteptate în următoarele cinci minute; atunci eticheta este „Val așteptat la …”.
- **`staff[].task`** este „Patrulează” pentru cei fără post.
- **Câmpurile provocărilor:**

| `kind` | Câmpuri | Cine răspunde | Reușită |
| --- | --- | --- | --- |
| `medical` | `place`, `severity` (1–3, atâția medici) | Doar personal `medical` | Medicii stau la fața locului 4 minute pentru fiecare grad de gravitate; cu mai puțini medici durează mai mult. Pierdută dacă nu ajunge nimeni până la `deadline_t` |
| `security` | `place`, `guards` (1–6) | Doar `securitate` | 5 minute de lucru cu toți cei ceruți; la fel ca mai sus |
| `gate_surge` | `gate` (o intrare în complex), `count`, `spread_s`, `lead_s` (0–3600, implicit 0, „Anunțat cu”) | Personalul trimis la acea poartă | Toți intră și așteptarea nu a trecut de `disp_fail_wait_s`. Cât poarta valului e deschisă, se judecă așteptarea ei; cât e închisă, cea mai lungă `gates[].wait_s` dintre intrările în complex (valul stă atunci la cealaltă intrare sau la poarta închisă). Nu se încheie „rezolvată” cât timp cineva din val este încă afară. Cu `lead_s`, valul sosește peste atâtea secunde: așteptarea se judecă abia de atunci, termenul se mută cu `lead_s`, iar `text` începe cu „sosesc de la …”. Prognoza dispecerului îl vede doar în ultimele cinci minute dinainte de sosire |
| `crowd` | `zone`, `count` | Securitatea trimisă în zonă | Zona are câți oameni de securitate cere, în cel mult 15 minute |
| `staff_shortage` | `share` (0,05–1), `role` (`any`, `poarta`, `securitate`, `medical`) | — | La cel mult 15 minute după plecare, nicio nevoie nu mai are lipsă |
| `gate_failure` | `gate` (o intrare în complex), `duration_s` | — | Poarta se redeschide singură; reușită dacă `gates[].wait_s` la celelalte intrări în complex, deschise sau închise, nu a trecut de `disp_fail_wait_s`. Doar poarta blocată și coada ei sunt lăsate deoparte; poarta Arenei nu contează |

- La `medical` și `security` cu `gate`, incidentul este lângă poartă, pe aleea ei, și are `gate_id`. `required` și `present` sunt oamenii ceruți și cei ajunși. La `gate_surge` și `crowd`, `required`, `present` și `responders` sunt ale porții sau ale zonei; la `staff_shortage` sunt totalurile tuturor nevoilor; la `gate_failure`, ale tuturor celorlalte porți, deschise sau închise.
- Personalul care răspunde la un incident merge de 1,8 ori mai repede decât de obicei.
- Un om din personal trimis de mână la locul unui incident (aceeași zonă, aceeași poartă sau la cel mult 20 m pe aceeași alee) intră la `responders` când ajunge, dacă are rolul potrivit și dacă incidentul nu are deja câți oameni cere (`required`); cei în plus rămân acolo ca personal obișnuit.
- **Un om acoperă un singur lucru.** Cine răspunde la un incident de lângă o poartă nu este numărat și ca un culoar al porții (`gates[].staff`); redevine culoar când incidentul se încheie (rezolvat, pierdut sau închis de mână), dacă a rămas la poartă, inclusiv când poarta aceea este chiar postul lui de bază.
- **Mai multe incidente deodată:** fiecare primește primul om înainte ca vreunul să primească al doilea. Un incident nou, la care nu răspunde nimeni, poate lua un om de la un incident care are cel puțin doi.
- **Incident pe o alee închisă:** nu este trimis nimeni, iar `text` spune „aleea este închisă: nimeni nu poate ajunge”. Dacă aleea se închide cât cineva este pe drum, omul este chemat înapoi.
- **Porțile:** `required` este numărul de culoare în plus de care e nevoie pentru ca așteptarea celor de la coadă să nu treacă de `disp_gate_wait_s`. Cât așteptarea este peste țintă, dispecerul nu ia pe nimeni de la poarta aceea, nici pentru un incident.
- **Poarta închisă cu coadă:** cât stau oameni la coada unei porți închise, poarta păstrează nevoia pe care ar avea-o dacă s-ar redeschide acum (cel puțin `disp_gate_min`), cu eticheta „Poartă închisă cu coadă la …”, `detail` „coadă N, poarta închisă, așteptare X min” și gravitatea cel puțin a unei cozi peste țintă. Scorul (`required`, `coverage`, `uncovered_staff_minutes`) păstrează nevoia întreagă, dar dispecerul nu trimite și nu ține acolo mai mult de `disp_gate_min` oameni: o poartă închisă nu servește pe nimeni, deci cine e peste minim poate fi luat pentru alte nevoi. Nevoia se socotește cu culoarele din clipa închiderii. O poartă închisă fără nimeni la coadă nu are nevoie, ca înainte.
- **Prognoza sosirilor** (nevoile porților, „Val așteptat la …”) numără o singură dată fiecare grup pe drum, inclusiv pe cei trimiși spre altă intrare, și lasă deoparte grupurile care nu vor veni: cele care nu mai vin deloc și cele care ar ajunge după închiderea porților.
- **Personal pus de mână pe o alee:** cine stă de mână (`staff add` sau `staff dispatch` cu `at`) într-un punct de pe o alee este steward al ei cât timp aleea are nevoie de stewarzi (`path:<id>`): de la sosire, dacă nevoia există atunci, sau de la primul ciclu de 30 de secunde după ce apare. E numărat la `present`, grăbește mersul pe alee și dispecerul nu mai trimite alții. Când nevoia aleii dispare, nu mai este steward, dar rămâne unde a fost pus. Încetează și când pleacă. Cine răspunde la un incident acolo nu este și steward.
- **Texte în română:** numerele scrise de dispecer în jurnal, în `needs[].detail` și în `challenges[].text` au virgulă zecimală („așteptare 1,3 min”). Câmpurile numerice din JSON rămân numere.
- **`series`** are în plus cheile `coverage`, `needs_open`, `staff_shortfall` și `gate_diverted_person_minutes` (valoarea cumulată din `score`, la fiecare minut).
- **`consistency`** are în plus verificarea `staffing`.
- **Scenarii:** o provocare se programează ca incident, cu `kind = "challenge"`, `challenge = "<fel>"` și câmpurile ei; un punct de pe hartă se scrie `point = [x, y]`, pentru că `at` este ora.
- **Comenzi programate:** un scenariu poate rula la o oră fixă o comandă obișnuită de operator, cu `kind = "command"`, `cmd = "<comandă>"` și câmpurile ei (de exemplu `cmd = "zone"`, `id = "muzeul-planetelor"`, `pull = 0.2`). Sunt permise doar `gate`, `zone`, `path`, `stand`, `wave`, `staff` și `set`; un punct se scrie tot `point = [x, y]`. Comanda trece prin aceeași validare și lasă aceeași linie în jurnal ca una dată din pagină, dar nu intră în istoricul comenzilor operatorului. În modul manual nu rulează; una refuzată apare în jurnal ca „Incident din scenariu respins: …”, iar seara continuă. Un `cmd` nepermis oprește încărcarea scenariului. Din pagină, `{"cmd": "incident", "kind": "command", …}` este refuzat. Un `set` programat nu trimite mesajul `settings`: pagina vede valoarea nouă la următorul `hello`.

### `inspect` pentru personal

Pe lângă câmpurile de mai sus, un om din personal are `pinned`, `need_id`, `challenge_id` (dacă răspunde la o provocare) și `shift` (`{"posts": [{"t": 0, "text": "…"}]}`, pe unde a fost mutat). Mai are `staff_state` (ca `staff[].state`), `home` (postul de bază, în forma lui `post` din `staffing`) și `eta_s`.

## Agentul de operațiuni: `status.agent`

Adăugat; o pagină veche îl ignoră, iar o pagină nouă tratează lipsa lui ca pe un flux oprit. Fila „Agent” din pagină îl arată (vezi `README.md`, „Fila Agent”). Este doar de citit: nu există nicio comandă nouă, iar o conexiune doar vizualizare primește exact același bloc.

Este mereu prezent în `status`. Fără fluxul operațional (fără `--publish --operations`) este doar `{"enabled": false}`. Cu el:

```json
"agent": {
  "enabled": true,
  "run_uid": "9f1c0e…",
  "link": {"pictures_sent": 412, "last_picture_age_s": 0.4, "commands_applied": 7, "commands_refused": 2,
           "ok": true, "error": null},
  "backend": {"mode": "autonomous", "status": "running", "available": true, "paused_reason": null},
  "commands": [{"seq": 9, "t": 13530.0, "issuer": "agent", "kind": "set_gate_lanes",
                "text": "Acces rapid Vest: 3 culoare de bază", "status": "applied", "code": null,
                "decision": "5be1c0d2"}],
  "score": {"now": {…}, "live": {…}, "baselines": {"no_dispatcher": {…}, "dispatcher_only": {…}}}
}
```

- `run_uid` este cel din `hello`: numele rulării din tabloul operațional.
- `link` este legătura cu backend-ul. `pictures_sent` și `commands_applied`, `commands_refused` sunt cifrele din `publisher` (`sent_operations`, `commands_applied`, `commands_refused`), numărate de la pornirea procesului. `last_picture_age_s` sunt secundele reale de când API-ul a primit ultimul tablou, `null` până la primul. `error` este ultima problemă care ține încă (un tablou refuzat, coada de comenzi care nu răspunde, livrarea căzută, întrebarea despre modul agentului cu alt răspuns decât 200 sau 404), `null` când nu este niciuna; o problemă dispare la primul apel reușit pe același drum. `ok` este adevărat când nu este nicio problemă și ultimul tablou a fost primit în ultimele 30 de secunde reale.
- `backend` este starea agentului de pe backend (`GET /v1/events/{event_id}/agent/mode`, contractul `AgentState`), întrebată pe un fir propriu la 3 secunde reale, deci nu întârzie niciodată un tablou sau un rezultat. Valorile `mode`, `status` și `available` trec așa cum le trimite backend-ul; pagina arată ca text o valoare pe care nu o cunoaște. `paused_reason` este mesajul din `paused_reason` al backend-ului sau `null`. Lipsește cât backend-ul nu are agentul (404), fără nicio eroare; atunci se întreabă din nou la 30 de secunde reale. Orice alt răspuns păstrează ultima stare cunoscută și se vede în `link.error`.
- `commands` sunt comenzile din coada backend-ului aplicate sau refuzate în această rulare, cea mai nouă prima, cel mult 30. `seq` le numără în rulare, de la 1; `t` este ora simulată la care s-au aplicat; `issuer` este `agent` sau `human`; `kind` este felul acțiunii din contract (`set_gate_lanes`, `move_staff`…; `null` dacă lipsește); `text` spune în română ce cere comanda, cu numele locurilor, iar la una refuzată și motivul; `status` este `applied` sau `refused`; `code` este codul refuzului (`unknown_place`…) sau `null`; `decision` sunt primele 8 caractere ale `decision_id`, sau `null`. O comandă citită din nou nu apare de două ori. Un `restart` golește lista.
- `score` este blocul `score` al celui mai nou tablou construit (`README.md`, „Tabloul operațional”), nu un calcul nou: `now` (`coverage`, `needs_open`, `staff_shortfall`, `incidents_open`), `live` și, doar pentru o rulare comparabilă cu reperele, `baselines`, tăiate la aceeași oră. Lipsește cât nu există încă niciun tablou. Singura diferență față de tablou: `stand_served`, `stand_abandoned` și `entered` sunt numere de vizitatori, iar o valoare între 1 și 9 devine `null` (pagina scrie „sub 10”). Tabloul poate lăsa deja afară una dintre aceste chei când valoarea este între 1 și 9: pentru ele, o cheie care lipsește înseamnă tot „sub 10”.
- Niciun câmp nu numește un angajat și niciunul nu are un număr de vizitatori între 1 și 9.

## Doar vizualizare

Pe domeniul public, camera de control este servită prin proxy-ul panoului, care pune `/public/` în fața fiecărei cereri (pagina la `/public/index.html`, socketul la `/public/ws`). O cerere publică primește mereu pagina și un socket, dar controlează simularea doar cu PIN-ul operatorului (`CONTROL_PIN` pe server, cookie-ul `festflow_pin` în browser):

- Fără PIN valid, conexiunea este **doar vizualizare**: `hello.view_only` este `true`. Primește tot ce primește orice pagină (`hello`, cadre, `status`, `log`, `settings`) și poate trimite doar `inspect`, `watch`, `series` și `subscribe`. Orice altă comandă, inclusiv una adăugată mai târziu, primește răspunsul obișnuit `error`, cu mesajul „Doar vizualizare. Introdu PIN-ul operatorului pentru control.”, și nu schimbă nimic.
- Cu PIN valid, conexiunea are control deplin, iar `hello.pin_control` este `true`: pagina arată „Ieși din control”, care șterge cookie-ul.
- `/public/pin` este formularul de PIN; după un PIN corect se întoarce la pagină. Fără `CONTROL_PIN` pe server, conexiunile publice rămân doar vizualizare.
- Conexiunile locale (fără `/public/`) au control deplin, fără PIN.

Pagina în doar vizualizare arată insigna „Doar vizualizare” cu butonul „Control cu PIN” și ascunde comenzile care ar fi refuzate. `index.html?doar-harta=1` arată doar harta cu oamenii, legenda și ora, pentru un `<iframe>` în paginile site-ului.
