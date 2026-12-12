# simulator/ — telefoane și senzori virtuali

Citește: `docs/09-simulator-harta-demo.md` (harta, cele trei feluri de telefoane, scenariul serii, demo-ul). Pentru prognoza pe care trebuie să o confirme: `docs/02-indicatori-si-prognoza.md`. Pentru senzorii virtuali: `docs/08-senzori-hardware.md`. Pentru varianta de semifinală: `docs/01-semifinala.md`.

- La semifinală: Python, lângă backend, cu același format de evenimente ca telefoanele reale. După: Swift, cu `LocationCore` comun cu aplicația.
- Adresa API-ului vine din configurare: `http://api:8000` din Docker, `http://127.0.0.1:8000` local.
- Trimite prin aceeași ingestie ca telefoanele reale; dispozitivele și senzorii virtuali sunt marcați ca virtuali.
- Telefoanele merg doar pe alei, cu viteză de pieton și eroare GPS de 5–15 m.
- Scenariul fix al serii este și testul de aur din CI; schimbările lui cer actualizarea valorilor așteptate.
- Motorul de simulare este task complex (Fable).
- Harta demo comună stă în `map/`, la rădăcina repo-ului: sursa în `map/demo-map.toml`, exportul în `map/demo-map.geojson`. Se editează doar sursa, apoi `uv run festflow-sim map build`. Formatul este în `map/README.md`, starea în `PROGRES.md`.
- Motorul stă în `src/festflow_sim/engine/` și se pornește cu `uv run festflow-sim run`; cum funcționează este în `README.md`. Protocolul cu pagina din `src/festflow_sim/ui/` este `PROTOCOL.md`: orice schimbare de mesaj se face întâi acolo.
- Verificările de consistență din `engine/observe.py` trebuie să rămână verzi; una picată este un defect al motorului, nu ceva de ascuns.
