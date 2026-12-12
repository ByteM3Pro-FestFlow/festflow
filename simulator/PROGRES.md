# Progres: simulator

Jurnalul de lucru al domeniului `simulator/`. Cele mai noi intrări sunt sus.

## 12 decembrie 2026: harta mutată în `map/`

**Stare:** gata. La cererea echipei, harta comună a ieșit din `simulator/` într-un director propriu la rădăcina repo-ului, ca celelalte componente să o poată folosi fără să intre în simulator.

- `map/demo-map.geojson` este fișierul de folosit; lângă el stau sursa (`demo-map.toml`), desenul (`demo-map.svg`) și documentația (`map/README.md`: zonele, formatul, cine o folosește și cum, regulile, cum se schimbă).
- Unealta `festflow-sim map build` și testele au rămas în `simulator/` și scriu în `map/`. Variabila `FESTFLOW_MAP_DIR` schimbă locul, de exemplu în Docker.
- Conținutul hărții nu s-a schimbat: fișierele generate sunt identice octet cu octet.
- De reparat într-un PR de contracte: `contracts/README.md` (rândul despre zone) și `contracts/openapi.yaml` (descrierea `ZoneProperties`) pomenesc încă vechea cale, `simulator/data/demo-map.geojson`.

## 12 decembrie 2026: harta refăcută după harta oficială

**Stare:** gata, cu teste. Prima variantă a hărții (mai jos) era inventată după descrierea din documentație și nu semăna cu locul real. Echipa a adus harta oficială NIBIRU 2026, iar harta demo a fost refăcută după ea.

Ce s-a schimbat:

- **Sursa.** Zonele, intrările și aleile au fost trasate peste harta oficială la rezoluție mare (`nibiru.net/harta`, 3840 × 2016 px) și trecute în metri în `map/demo-map.toml`. Scara, 0,296 m pe pixel, vine din distanța reală dintre cele două intrări.
- **Așezarea pe glob.** Harta stă peste conturul real al complexului din OpenStreetMap, cu accesul Vest drept ancoră și o rotire de 20°. Acoperirea dintre conturul hărții și cel real este de 74 % (raport intersecție/reuniune): desenul oficial este stilizat și cu circa 13 % mai mare decât terenul (233.000 m² față de 205.000 m²).
- **Zonele.** Nouă zone după legenda oficială: Nibiru Arena (A), Scena centrală (B), Berăria (C), The Fool (D), Hype Play (E), Parcul de distracții (F), Muzeul Planetelor (G), Space Theatre (I) și Food Corner. Tabelul este în `map/README.md`.
- **Promenada nu mai este o zonă.** Pe harta oficială, promenada este tot complexul cu acces liber, nu o fâșie. Ce este în perimetru și în afara zonelor este promenadă. Tipul de zonă `promenade` a dispărut.
- **Porțile.** Cele două intrări în complex stau pe perimetru și au `zone_id: "perimetru"`; poarta Arenei ține de `arena`.
- **Id-uri păstrate pentru contracte.** Contractele din `main` dau ca exemple id-uri din prima hartă. Unde există un corespondent, id-ul a rămas: `arena`, `sala-comedie` (The Fool), `loc-joaca` (Hype Play), `beraria`, `parc-distractii`, `poarta-vest`, `poarta-est`, `poarta-arena` și senzorii lor. Au dispărut `promenada`, `zona-mancare`, `terasa-baruri` și `targ`.
- **Aleile.** Bulevardul de nord, bulevardul de est, axa centrală, aleea de vest și aleea de sud, plus alei scurte spre fiecare zonă: 32 de noduri, 33 de segmente.
- **Regula de distanță.** Distanța minimă între zone a scăzut de la 15 m la 8 m, pentru că locațiile reale sunt apropiate. Cele mai strânse perechi: The Fool și Space Theatre (8 m), Arena și Muzeul Planetelor (9 m).
- **Teste.** 55 de teste; cele legate de așezare verifică acum poziția relativă a zonelor de pe harta oficială, drumurile și rotirea de 20°.

### Întrebări lămurite cu echipa

**Fiecare componentă își pune propria logică peste hartă? Și aspectul?** Da. Harta este doar date comune, iar logica și aspectul rămân ale fiecărei componente: aplicația iOS află zona și aplică regulile de vizită, backend-ul calculează vizite și ocupare, panoul colorează și filtrează, simulatorul plimbă telefoanele pe alei. Fișierul nu conține culori sau stiluri. Singura logică repetată este „în ce zonă cade un punct”, care trebuie să dea același răspuns peste tot. Tabelul complet este în `map/README.md`, secțiunea „Cine folosește harta și cum”.

**De ce nu arăta prima hartă ca Nibiru?** Fusese inventată după descrierea din documentație, fără planul oficial. Echipa a adus harta oficială (`simulator/harta_nibiru.jfif`, 764 × 401 px, prea mică pentru legendă), iar varianta la rezoluție mare a fost luată de pe `nibiru.net/harta`.

### Alegeri făcute

| Alegere | De ce |
| --- | --- |
| Nouă zone, nu toate locațiile din legendă | Terenurile de sport, roata panoramică, rollerul, șirul de standuri de pe bulevardul de nord și magazinul sunt sub 40 m sau lipite de alte zone. Rămân promenadă. |
| „Scena centrală” este Nibiru Central Stage, zonă cu acces liber | Așa este pe harta oficială. Programul cu bilet (Main Stage) se ține în Nibiru Arena. |
| Numele oficiale ale locațiilor, fără sponsori | Echipa Nibiru își recunoaște locațiile; mărcile partenerilor nu au ce căuta într-un demo. |
| Capacitățile zonelor | Presupuneri pentru demo. Arena are 30.000 și Berăria 1.000, cifrele publice. |
| Toți cei trei senzori sunt marcați virtuali | Nu se știe încă la ce poartă stă senzorul real. |
| Imaginea hărții oficiale nu este în repo | Este materialul Nibiru; în repo intră doar reconstituirea. `simulator/harta_nibiru.jfif` a rămas necomis. |

### De hotărât de către echipă

- La ce poartă stă senzorul real (se schimbă `virtual` la acel senzor).
- Unde se ancorează harta la demo: pe locul real (acum) sau lângă hackathon.
- Dacă zonele apropiate (The Fool, Space Theatre, Food Corner) trebuie unite: la 8–9 m distanță, eroarea GPS de 5–15 m va muta uneori un telefon în zona vecină, iar regulile de confirmare a vizitei trebuie să ducă greul.
- Pentru contracte (PR separat în `main`): tipul de zonă `promenade` nu mai este folosit de nicio zonă, iar exemplul `contracts/examples/location-events/batch.json` pomenește zona `terasa-baruri`, care nu mai există.
- Aplicația iOS are date de probă cu o zonă `promenada`; când trece pe harta reală, promenada este perimetrul.

### De știut pentru motorul de simulare

- Niciun nod al grafului nu stă în interiorul unei zone: nodurile de intrare sunt pe marginea zonei. Motorul trebuie să ducă singur telefoanele în interior, cât mai departe de margine.
- Un punct aflat exact pe o margine poate cădea de oricare parte la `zone_at` și `in_perimeter`.
- Sosirile din afară (pragurile de 50, 15 și 3 km) nu au drumuri pe hartă; parcarea, stația de autobuz și gara sunt la vest de calea ferată, în afara perimetrului.

### Ce urmează

1. Motorul de simulare (taskul 7): mers pe graful de alei, timp accelerat, comportament după favoriți, eroare GPS. Are nevoie de formatul evenimentelor din `contracts/`; până atunci lucrează cu un model intern.
2. Programul Beach, Please! 2025 ca fișier de date (cealaltă jumătate a taskului 4).
3. Senzorii virtuali (taskul 17) și scenariul de aur (taskul 18).

## 12 decembrie 2026: prima hartă demo (înlocuită)

Prima variantă: un dreptunghi de 650 × 300 m cu o promenadă de 44 m pe mijloc și opt zone de o parte și de alta, inventată după descrierea din `docs/09`, fără planul oficial. A adus uneltele care au rămas: sursa în metri, proiecția metri ↔ WGS84, validarea regulilor, exportul și importul GeoJSON, desenul și comenzile `festflow-sim map build` și `map check`. Un verificator cu context curat a recalculat independent distanțele din GeoJSON (abatere maximă 1,6 cm), iar lipsurile găsite în validare și în teste au fost reparate.
