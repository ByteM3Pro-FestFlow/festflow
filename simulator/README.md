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

Harta este reconstituită după harta oficială NIBIRU 2026 ([nibiru.net/harta](https://nibiru.net/harta)) și așezată peste locul real de lângă Costinești: un complex de circa 575 × 460 m, 9 zone, două intrări în complex și poarta Arenei, fiecare cu senzorul ei, perimetrul ca geofence și aleile principale. Nu este planul oficial.

| Zonă | Id | Pe harta oficială | Tip | Bilet | Mărime | Capacitate |
| --- | --- | --- | --- | --- | --- | --- |
| Nibiru Arena | `arena` | A | scenă | **da** | 132 × 116 m | 30.000 |
| Scena centrală | `scena-centrala` | B, Nibiru Central Stage | scenă | nu | 119 × 70 m | 5.000 |
| Berăria Nibiru | `beraria` | C | bar | nu | 52 × 61 m | 1.000 |
| The Fool | `sala-comedie` | D, sala de stand-up | scenă | **da** | 93 × 41 m | 800 |
| Hype Play | `loc-joaca` | E | atracție | nu | 78 × 110 m | 1.500 |
| Parcul de distracții | `parc-distractii` | F | atracție | nu | 94 × 53 m | 1.500 |
| Muzeul Planetelor | `muzeul-planetelor` | G, cu Expo Reptile și The Bus | atracție | nu | 191 × 178 m | 3.000 |
| Space Theatre | `space-theatre` | I, cu Piațeta Nibiru | atracție | nu | 59 × 42 m | 500 |
| Food Corner | `food-corner` | standurile de mâncare și Fashion Street | standuri | nu | 182 × 75 m | 3.000 |

Tot ce este în perimetru și nu ține de o zonă este promenadă cu acces liber; nu există o zonă „promenadă”.

Porți, fiecare cu senzorul ei: `poarta-vest` (accesul rapid dinspre calea ferată, în nord-vest), `poarta-est` (accesul rapid dinspre mare, în sud-est), amândouă pe perimetru, și `poarta-arena`.

### Formatul GeoJSON

Un singur `FeatureCollection`, cu coordonate `[lon, lat]`. Fiecare element are `properties.kind` și `properties.id`. Id-urile sunt unice în cadrul unui `kind`: o poartă apare și ca `gate`, și ca `path_node`, cu același id.

| `kind` | Geometrie | Proprietăți |
| --- | --- | --- |
| `perimeter` | Polygon | `name`, `area_m2`, `monitor_circle` (`center`, `radius_m`): cercul care cuprinde perimetrul, pentru geofence-urile circulare din iOS |
| `zone` | Polygon | `name`, `zone_type` (`stage`, `bar`, `stand`, `attraction`), `requires_ticket`, `capacity`, `area_m2`, opțional `stage_name` |
| `gate` | Point | `name`, `radius_m`, `zone_id`: unde intri prin poartă, adică o zonă sau, pentru intrările în complex, perimetrul (`perimetru`) |
| `sensor` | Point | `name`, `gate_id`, `virtual` |
| `path_node` | Point | `node_kind` (`gate`, `junction`, `entry`), opțional `zone_id` |
| `path` | LineString | `from`, `to` (id-uri de noduri), `path_type` (`promenade` = alee principală, `alley` = alee scurtă spre o zonă), `width_m`, `length_m` |

Membrul `festflow` de la rădăcină ține `map_id`, `map_name`, `version`, `simulated: true`, `size_m` și ancora. Cu ancora, orice client poate trece înapoi în metri; în Python: `festflow_sim.demo_map.from_geojson`.

Zonele nu se suprapun: un punct cade în cel mult o zonă. Aleile trec printre zone și ating doar marginea zonei în care duc.

### Mutarea hărții

Ancora din `[anchor]` leagă un punct al hărții (accesul Vest) de locul lui real de pe glob, iar `bearing_deg = 20` rotește harta ca pe teren. Pentru un loc deschis de lângă hackathon se schimbă `lat`, `lon` și `bearing_deg`, apoi `uv run festflow-sim map build`. Testul care verifică așezarea peste Nibiru trebuie actualizat odată cu ancora.

### Reguli verificate

`map build` refuză să scrie o hartă care încalcă o regulă, iar testele verifică același lucru:

- fiecare zonă are cel puțin 40 m lățime (pragul de 30–40 m cerut de GPS);
- zonele nu se suprapun și stau la cel puțin 8 m una de alta;
- zonele stau în perimetru, la cel puțin 10 m de el;
- fiecare zonă are cel puțin o intrare legată de alei, graful de alei este conex și cel puțin o poartă stă pe perimetru;
- aleile nu trec prin alte zone; porțile stau pe marginea zonei lor; fiecare senzor stă în raza porții lui.
