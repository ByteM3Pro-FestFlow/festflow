# Simulatorul FestFlow

Telefoane și senzori virtuali, plus unealta care generează harta demo comună din `map/`. Deocamdată există harta; motorul de simulare urmează (vezi `PROGRES.md`).

## Comenzi

Din `simulator/`, cu [uv](https://docs.astral.sh/uv/):

```bash
uv sync                          # instalează dependențele
uv run festflow-sim map build    # validează sursa și regenerează GeoJSON-ul, desenul și listele de puncte de interes
uv run festflow-sim map check    # validează și verifică dacă fișierele generate sunt la zi
uv run pytest                    # testele
uv run ruff check . && uv run ruff format --check .
```

## Harta demo

Harta comună stă în [`map/`](../map/README.md), la rădăcina repo-ului, ca toate componentele să o poată citi: fișierul de folosit este `map/demo-map.geojson`, iar formatul, zonele și regulile sunt descrise în `map/README.md`. Aici, în `simulator/`, stau doar unealta care o generează (`festflow-sim map build`, din `src/festflow_sim/demo_map/`) și testele ei.

Simulatorul caută harta în `map/` sau, dacă este setată, la calea din variabila `FESTFLOW_MAP_DIR` (de exemplu în Docker).
