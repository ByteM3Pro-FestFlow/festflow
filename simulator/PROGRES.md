# Progres: simulator

Jurnalul de lucru al domeniului `simulator/`. Cele mai noi intrări sunt sus.

## 12 decembrie 2026: harta demo

**Stare:** gata, cu teste. Acoperă punctul „Harta demo ca GeoJSON: zone, alei, porți, senzori” din `docs/01-semifinala.md` (taskul 4, partea de hartă).

Ce există:

- `data/demo-map.toml`: sursa hărții, în metri.
- `data/demo-map.geojson` și `data/demo-map.svg`: exportul și desenul, generate cu `uv run festflow-sim map build`.
- `src/festflow_sim/demo_map/`: modelul, proiecția metri ↔ WGS84, validarea regulilor, exportul și importul GeoJSON, desenul.
- `tests/test_demo_map.py`: 52 de teste. Verifică deciziile din `docs/09`, regulile geometrice, proiecția, formatul GeoJSON, drumul dus-întors GeoJSON → metri și faptul că fișierele generate sunt la zi.

Formatul și regulile sunt descrise în `README.md`.

### Alegeri făcute

Documentația fixează dimensiunile, numărul de zone și de senzori, cele două zone cu bilet și modelul cu promenadă. Restul a fost ales aici; fiecare punct se poate schimba din `demo-map.toml`.

| Alegere | De ce |
| --- | --- |
| Harta stă în `simulator/data/` | `docs/09` leagă harta de simulator, iar un task atinge un singur director. Backend-ul și panoul o citesc de aici sau o primesc prin API. |
| Cele 9 zone: promenada, Arena, Sala de comedie, Berăria, Zona de mâncare, Parcul de distracții, Locul de joacă, Terasa cu baruri, Târgul de standuri | Figura originală din plan s-a pierdut la export. Zonele urmează ce are Nibiru în realitate (arenă, sală de comedie, berărie, promenadă cu parc de distracții și loc de joacă) și acoperă toate tipurile din `zones`. |
| „Scena centrală” este scena din Arena, nu o zonă separată | Programul de pe Main Stage se ține în zona cu bilet. Întrebarea „câți oameni sunt la Scena centrală” se rezolvă prin `stage_name` al zonei `arena`. |
| Porțile sunt puncte cu rază, nu poligoane | O poartă ca poligon ar fi sub pragul de 30–40 m și s-ar suprapune cu promenada. |
| Ancora implicită: centrul Nibiru din OpenStreetMap (43,9643° N, 28,6430° E), bearing 0 | Harta de 650 × 300 m încape în dreptunghiul care încadrează conturul real al complexului, nu exact în contur. Întrebarea despre ancoră din `docs/15` rămâne deschisă; mutarea cere doar trei numere. |
| Capacitățile zonelor | Presupuneri pentru demo. Arena are 30.000, ca arena reală. |
| Toți cei trei senzori sunt marcați virtuali | Nu se știe încă la ce poartă stă senzorul real. |
| Chei și valori de tip în engleză (`zone_type`, `stage`), id-uri și nume afișate în română (`beraria`, „Berăria”) | Cheile urmează tabelele din `docs/06`; id-urile sunt date, nu cod. |
| Tipul de zonă `promenade` | `docs/06` nu are un tip pentru promenadă. Backend-ul trebuie să accepte această valoare. Perimetrul și porțile nu sunt exportate ca zone, ci ca `perimeter` și `gate`. |

### De hotărât de către echipă

- La ce poartă stă senzorul real (se schimbă `virtual` la acel senzor).
- Unde se ancorează harta la demo: Costinești sau lângă hackathon.
- Dacă „9 zone” din `docs/09` numără și promenada (așa este acum) sau înseamnă 9 zone plus promenada.
- Dacă Arena trebuie împărțită în două zone (scenă și baruri), ca timpul la scenă să se vadă separat de timpul la bar în interiorul zonei cu bilet.
- Proprietățile din GeoJSON sunt de fapt un contract. Când apar contractele din `contracts/`, schema hărții ar trebui să ajungă acolo.

### Verificare

Un verificator cu context curat a recalculat independent distanțele din GeoJSON (abatere maximă 1,6 cm față de sursa în metri), orientarea, suprapunerile și graful de alei. Verdict: trece. Problemele găsite au fost reparate: regula de lățime nu prindea zonele subțiri neconvexe, nodurile de tip poartă și pozițiile senzorilor nu erau verificate, iar testele lăsau să treacă o proiecție greșită cu 2 m.

### De știut pentru motorul de simulare

- Niciun nod al grafului nu stă în interiorul unei zone, în afară de promenadă: nodurile de intrare sunt pe marginea zonei. Motorul trebuie să ducă singur telefoanele în interior, la cel puțin 15 m de margine, ca eroarea GPS să nu le scoată din zonă.
- Un punct aflat exact pe o margine poate cădea de oricare parte la `zone_at` și `in_perimeter`.

### Ce urmează

1. Motorul de simulare (taskul 7): mers pe graful de alei, timp accelerat, comportament după favoriți, eroare GPS. Are nevoie de formatul evenimentelor din `contracts/`; până atunci lucrează cu un model intern.
2. Programul Beach, Please! 2025 ca fișier de date (cealaltă jumătate a taskului 4).
3. Senzorii virtuali (taskul 17) și scenariul de aur (taskul 18).
