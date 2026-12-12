# sensors/ — puntea senzorilor de la intrări

Citește: `docs/08-senzori-hardware.md` (fluxul, formatul comun, limitele, hardware-ul). Pentru tabelele `sensors` și `sensor_readings`: `docs/06-backend.md`. Pentru senzorii virtuali de la demo: `docs/09-simulator-harta-demo.md`.

- Python, pe un Raspberry Pi, cu un senzor ToF și unul radar la aceeași poartă.
- Puntea traduce ce citesc senzorii în formatul comun din `contracts/` (senzor, moment, treceri, direcție dacă se cunoaște) și trimite la endpoint-ul de senzori din API, separat de cel al telefoanelor.
- Adresa API-ului vine din configurare: `https://api.andreinita.com` pe Pi, `http://127.0.0.1:8000` local. Niciun token în repo.
- Pi-ul face doar conexiuni de ieșire; nu deschide porturi.
- Un senzor care tace apare în panou ca „fără date”, nu ca zero treceri.
