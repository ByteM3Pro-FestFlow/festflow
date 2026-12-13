# sensors/ — senzorul de la porți și de la coada de la bar

Citește: `docs/08-senzori-hardware.md` (fluxul, formatul comun, limitele, hardware-ul). Pentru tabelele `sensors` și `sensor_readings`: `docs/06-backend.md`. Pentru senzorii virtuali de la demo: `docs/09-simulator-harta-demo.md`.

- Python, pe un Raspberry Pi 4, cu radar LD2450 și, opțional, laser ToF VL53L0X. Unitatea de demo nu are laser: la poartă numără doar radarul (`README.md`, „Fără laser”). Două moduri: poartă și coadă la bar.
- Cum se montează, pornește și testează: `README.md`. Testele din `tests/` se rulează după orice schimbare de logică.
- Doar modul poartă trimite la server; coada de la bar nu are loc în contracte.
- Interfața este aplicația SwiftUI din `ios/` (din acest director); Pi-ul dă doar date: `GET /data` și `GET /stream` (fiecare cadru, pe aceeași conexiune), plus `POST /set` și `POST /reset`, care cer cheia din `FESTFLOW_KEY`. Proiectul se generează cu XcodeGen; `.xcodeproj` nu se editează.
- Puntea traduce ce citesc senzorii în formatul comun din `contracts/` (senzor, moment, treceri, direcție dacă se cunoaște) și trimite la endpoint-ul de senzori din API, separat de cel al telefoanelor.
- Adresa API-ului vine din configurare: `https://api.andreinita.com` pe Pi, `http://127.0.0.1:8000` local. Niciun token în repo.
- Unitatea se anunță în rețeaua locală prin Bonjour (`_festflow-senzor._tcp`, `advertise.py`), ca aplicația s-o găsească fără adresă scrisă de mână.
- Dinspre internet nu intră nimic: Pi-ul doar trimite spre API. Datele de pe portul 8080 sunt pentru aplicație, în rețeaua locală.
- Un senzor care tace apare în panou ca „fără date”, nu ca zero treceri.
