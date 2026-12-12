# Harta demo FestFlow

Harta comună a demo-ului: zonele, perimetrul, porțile, senzorii și aleile complexului. O folosesc aplicația iOS, backend-ul, panourile web și simulatorul. Stă aici, în afara oricărei componente, ca fiecare să o poată citi direct.

**Fișierul de folosit este `demo-map.geojson`.** Celelalte două sunt sursa lui și un desen de verificare.

![Harta demo](demo-map.svg)

| Fișier | Ce este |
| --- | --- |
| `demo-map.geojson` | **Harta de folosit**: exportul în WGS84, pentru aplicație, backend, panouri și simulator. Generat. |
| `demo-map.toml` | Sursa, în metri. Singurul fișier care se editează de mână. |
| `demo-map.svg` | Desenul la scară, pentru verificare și documentație. Generat. |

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

## Cine folosește harta și cum

Harta este doar date comune: forme, id-uri, nume, bilet sau acces liber, capacitate. Fiecare componentă își construiește peste ea propria logică și propriul aspect; nimic din acestea nu stă în fișier.

| Componentă | De unde ia harta | Logica ei | Aspectul ei |
| --- | --- | --- | --- |
| Aplicația iOS | Zonele și perimetrul, de la backend (`GET /v1/events/{event_id}/zones`) | Află în ce zonă este telefonul și aplică regulile de vizită: 2 minute pentru confirmare, două puncte în afară pentru ieșire | Își desenează singură ecranul cu harta, în tema aplicației |
| Backend | Încarcă fișierul și servește zonele și senzorii prin API | Transformă evenimentele în vizite, ocupare și timp petrecut pe zonă | Nu are |
| Panoul web | Zonele și perimetrul, de la backend | Colorează zonele după ocupare, arată punctele care se mișcă, filtrează după zonă | Desenează harta în stilul panoului |
| Simulatorul | Citește fișierul direct | Plimbă telefoanele virtuale pe alei și pune senzorii virtuali la porți | Nu are |

De reținut:

- **Aspectul nu este în hartă.** Fișierul nu are culori, simboluri sau stiluri. `demo-map.svg` este doar un desen de verificare, nu interfața cuiva.
- **Aleile nu trec prin API**, conform `contracts/README.md`. Le folosește simulatorul; panoul le desenează ca fundal, citite direct din fișier.
- **O singură logică se repetă: în ce zonă cade un punct.** O au aplicația (`LocationCore`), simulatorul (`DemoMap.zone_at`) și, eventual, backend-ul, iar răspunsurile trebuie să coincidă. Harta ajută prin faptul că zonele nu se suprapun, dar un punct aflat exact pe o margine poate fi judecat diferit. Planul complet scapă de repetare rulând în simulator codul de localizare al aplicației; la semifinală sunt implementări separate.

Starea la 12 decembrie 2026: aplicația iOS desenează încă zone de probă scrise în cod, după prima schemă a hărții, și trebuie trecută pe zonele din API. Panoul citește fișierul direct, până când zonele vin din API. Backend-ul nu are încă nimic legat de zone.

## Formatul GeoJSON

Un singur `FeatureCollection`, cu coordonate `[lon, lat]`. Fiecare element are `properties.kind` și `properties.id`. Id-urile sunt unice în cadrul unui `kind`: o poartă apare și ca `gate`, și ca `path_node`, cu același id.

| `kind` | Geometrie | Proprietăți |
| --- | --- | --- |
| `perimeter` | Polygon | `name`, `area_m2`, `monitor_circle` (`center`, `radius_m`): cercul care cuprinde perimetrul, pentru geofence-urile circulare din iOS |
| `zone` | Polygon | `name`, `zone_type` (`stage`, `bar`, `stand`, `attraction`), `requires_ticket`, `capacity`, `area_m2`, opțional `stage_name` |
| `gate` | Point | `name`, `radius_m`, `zone_id`: unde intri prin poartă, adică o zonă sau, pentru intrările în complex, perimetrul (`perimetru`) |
| `sensor` | Point | `name`, `gate_id`, `virtual` |
| `path_node` | Point | `node_kind` (`gate`, `junction`, `entry`), opțional `zone_id` |
| `path` | LineString | `from`, `to` (id-uri de noduri), `path_type` (`promenade` = alee principală, `alley` = alee scurtă spre o zonă), `width_m`, `length_m` |

Membrul `festflow` de la rădăcină ține `map_id`, `map_name`, `version`, `simulated: true`, `size_m` și ancora. Cu ancora, orice client poate trece înapoi în metri; în Python: `festflow_sim.demo_map.from_geojson`, din `simulator/`.

Zonele nu se suprapun: un punct cade în cel mult o zonă. Aleile trec printre zone și ating doar marginea zonei în care duc.

## Mutarea hărții

Ancora din `[anchor]` leagă un punct al hărții (accesul Vest) de locul lui real de pe glob, iar `bearing_deg = 20` rotește harta ca pe teren. Pentru un loc deschis de lângă hackathon se schimbă `lat`, `lon` și `bearing_deg`, apoi se regenerează harta (vezi mai jos). Testul din `simulator/` care verifică așezarea peste Nibiru trebuie actualizat odată cu ancora.

## Reguli verificate

`map build` refuză să scrie o hartă care încalcă o regulă, iar testele din `simulator/` verifică același lucru:

- fiecare zonă are cel puțin 40 m lățime (pragul de 30–40 m cerut de GPS);
- zonele nu se suprapun și stau la cel puțin 8 m una de alta;
- zonele stau în perimetru, la cel puțin 10 m de el;
- fiecare zonă are cel puțin o intrare legată de alei, graful de alei este conex și cel puțin o poartă stă pe perimetru;
- aleile nu trec prin alte zone; porțile stau pe marginea zonei lor; fiecare senzor stă în raza porții lui.

## Cum se schimbă harta

Se editează doar `demo-map.toml`, apoi se regenerează celelalte două fișiere cu unealta din `simulator/`:

```bash
cd simulator
uv run festflow-sim map build    # validează sursa și rescrie demo-map.geojson și demo-map.svg
uv run festflow-sim map check    # verifică regulile și dacă fișierele generate sunt la zi
uv run pytest                    # testele hărții
```

O schimbare de id, de tip de zonă sau de proprietate atinge și contractele din `contracts/`, care citează id-urile de aici. Jurnalul schimbărilor și alegerile făcute sunt în `simulator/PROGRES.md`.

În Docker, simulatorul și backend-ul nu văd rădăcina repo-ului: directorul `map/` trebuie copiat sau montat în imagine. Simulatorul îl caută la calea din variabila `FESTFLOW_MAP_DIR`.
