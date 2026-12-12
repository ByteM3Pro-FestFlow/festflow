# Simulatorul FestFlow

Telefoane și senzori virtuali, plus harta demo pe care se mișcă. Deocamdată există harta; motorul de simulare urmează (vezi `PROGRES.md`).

## Comenzi

Din `simulator/`, cu [uv](https://docs.astral.sh/uv/):

```bash
uv sync                          # instalează dependențele
uv run festflow-sim map build    # validează sursa și regenerează GeoJSON-ul și desenul
uv run festflow-sim map check    # validează și verifică dacă fișierele generate sunt la zi
uv run pytest                    # testele
uv run ruff check . && uv run ruff format --check .
```

## Harta demo

![Harta demo](data/demo-map.svg)

| Fișier | Ce este |
| --- | --- |
| `data/demo-map.toml` | **Sursa**, în metri. Singurul fișier care se editează de mână. |
| `data/demo-map.geojson` | Exportul în WGS84, pentru aplicație, backend, panouri și simulator. Generat. |
| `data/demo-map.svg` | Desenul la scară, pentru verificare și documentație. Generat. |

Harta urmează `docs/09-simulator-harta-demo.md`: un complex de 650 × 300 m, o promenadă de 44 m cu acces liber, 9 zone, 3 porți cu câte un senzor, perimetrul ca geofence și alei scurte de la promenadă la fiecare zonă. Nu este planul oficial Nibiru.

| Zonă | Id | Tip | Bilet | Mărime | Capacitate |
| --- | --- | --- | --- | --- | --- |
| Promenada | `promenada` | promenadă | nu | 650 × 44 m | 8.000 |
| Arena (Scena centrală) | `arena` | scenă | **da** | 256 × 98 m | 30.000 |
| Sala de comedie | `sala-comedie` | scenă | **da** | 100 × 98 m | 1.500 |
| Berăria | `beraria` | bar | nu | 110 × 98 m | 1.500 |
| Zona de mâncare | `zona-mancare` | stand | nu | 100 × 98 m | 1.500 |
| Parcul de distracții | `parc-distractii` | atracție | nu | 200 × 98 m | 3.000 |
| Locul de joacă | `loc-joaca` | atracție | nu | 110 × 98 m | 1.000 |
| Terasa cu baruri | `terasa-baruri` | bar | nu | 120 × 98 m | 2.000 |
| Târgul de standuri | `targ` | stand | nu | 136 × 98 m | 1.500 |

Porți, fiecare cu senzorul ei: `poarta-vest` și `poarta-est` (capetele promenadei, pe perimetru) și `poarta-arena`.

### Formatul GeoJSON

Un singur `FeatureCollection`, cu coordonate `[lon, lat]`. Fiecare element are `properties.kind` și `properties.id`. Id-urile sunt unice în cadrul unui `kind`: o poartă apare și ca `gate`, și ca `path_node`, cu același id.

| `kind` | Geometrie | Proprietăți |
| --- | --- | --- |
| `perimeter` | Polygon | `name`, `area_m2`, `monitor_circle` (`center`, `radius_m`): cercul care cuprinde perimetrul, pentru geofence-urile circulare din iOS |
| `zone` | Polygon | `name`, `zone_type` (`promenade`, `stage`, `bar`, `stand`, `attraction`), `requires_ticket`, `capacity`, `area_m2`, opțional `stage_name` |
| `gate` | Point | `name`, `radius_m`, `zone_id` (zona în care intri prin poartă) |
| `sensor` | Point | `name`, `gate_id`, `virtual` |
| `path_node` | Point | `node_kind` (`gate`, `junction`, `entry`), opțional `zone_id` |
| `path` | LineString | `from`, `to` (id-uri de noduri), `path_type` (`promenade`, `alley`), `width_m`, `length_m` |

Membrul `festflow` de la rădăcină ține `map_id`, `map_name`, `version`, `simulated: true`, `size_m` și ancora. Cu ancora, orice client poate trece înapoi în metri; în Python: `festflow_sim.demo_map.from_geojson`.

Zonele nu se suprapun: un punct cade în cel mult o zonă. Între promenadă și celelalte zone rămâne o fâșie de 18 m care nu aparține niciunei zone; aleile o traversează.

### Mutarea hărții

Ancora din `[anchor]` leagă centrul hărții de un punct de pe glob. Implicit este centrul complexului Nibiru din OpenStreetMap, la Costinești. Pentru un loc deschis de lângă hackathon se schimbă `lat`, `lon` și, la nevoie, `bearing_deg` (direcția busolei spre care arată nordul hărții), apoi `uv run festflow-sim map build`. Testul care verifică așezarea peste Nibiru trebuie actualizat odată cu ancora.

### Reguli verificate

`map build` refuză să scrie o hartă care încalcă o regulă, iar testele verifică același lucru:

- fiecare zonă are cel puțin 40 m lățime (pragul de 30–40 m cerut de GPS);
- zonele nu se suprapun și stau la cel puțin 15 m una de alta (eroarea GPS simulată este de 5–15 m);
- zonele stau în perimetru, la cel puțin 10 m de el; doar promenada îl atinge, la porți;
- fiecare zonă se leagă de promenadă printr-o alee, iar graful de alei este conex;
- aleile nu trec prin alte zone; porțile stau pe marginea zonei lor; fiecare senzor stă în raza porții lui.
