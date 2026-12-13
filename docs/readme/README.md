# Imaginile din README-ul repo-ului

Capturile folosite de `README.md` din rădăcină. Toate arată date simulate. Restul imaginilor din README vin direct din `docs/prezentare/img/`.

| Fișier | Ce arată | De unde vine |
| --- | --- | --- |
| `panou-acum.png`, `panou-seara.png`, `panou-zone.png` | Vederile „Acum”, „Seara” și „Zone” din `/admin` | Panoul pornit local, fără server, cu seara pe pauză; 1440 × 900 la densitate 2 |
| `business.jpg` | Partea de sus a paginii `/business` | Decupată din `docs/prezentare/img/business-standuri.jpg` |
| `ios-bilet.png` | Festivalurile, pagina festivalului, cumpărarea, biletul, programul | Simulator, schema `FestFlowDemo`; pagina festivalului și cumpărarea din `docs/prezentare/img/` |
| `ios-harta.png` | Harta, filtrul de activări, o zonă aleasă, lista de locuri | Simulator, schema `FestFlowDemo` |
| `ios-poveste.png` | „Festivalul tău” și patru cadre ale poveștii | Simulator, schema `FestFlowDemo`; cadrul cu timpul din `docs/prezentare/img/` |

Capturile din Simulator sunt făcute la 13 decembrie 2026, pe iPhone 17 Pro Max, în tema închisă, cu bara de stare la 9:41.

## Cum se refac

- **Panoul:** din `web/`, `AGENT_UI=1 npm run dev`, apoi `/admin`. Apasă „Pauză” înainte de captură, ca cifrele să nu fie prinse în mijlocul animației.
- **Aplicația:** argumentele de lansare din `ios/README.md`, secțiunea „Un ecran anume, pentru capturi”. Rândurile sunt câte patru sau cinci capturi alăturate, fiecare la 400 px lățime, cu colțuri rotunjite și fundal transparent.
