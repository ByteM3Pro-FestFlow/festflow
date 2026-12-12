# Progres: simulator

Jurnalul de lucru al domeniului `simulator/`. Cele mai noi intrări sunt sus.

## 12 decembrie 2026: harta detaliată în `main`, cu schemă și liste pentru celelalte echipe

**Stare:** gata, cu teste. Harta cu punctele de interes intră în `main` fără motorul de simulare, iar celelalte echipe primesc tot ce le trebuie ca să o folosească fără să intre în simulator.

- **`map/demo-map.schema.json`:** JSON Schema (draft 2020-12) pentru tot fișierul GeoJSON: fiecare `kind`, proprietățile obligatorii și opționale, `zone_type`, categoriile, forma id-urilor. Este închisă (`additionalProperties: false`), deci o proprietate nouă în hartă cere și o schimbare în schemă. Testele validează exportul cu ea, verifică opt exporturi stricate care trebuie respinse și cer ca listele din schemă să fie cele din `demo_map/model.py`. Dependență nouă doar pentru teste: `jsonschema`.
- **`map/pois.json` și `map/pois.csv`:** punctele de interes ca listă plată (`id`, `name`, `category`, `brand`, `legend`, `legend_section`, `zone_id`, `lat`, `lon`, `x_m`, `y_m`, `footprint_m`), generate de `map build` din aceeași hartă. `map check` pică dacă sunt vechi sau lipsesc. `lat` și `lon` sunt exact coordonatele din GeoJSON.
- **`map/copiaza-in-backend.sh`:** aduce la zi copia din `backend/festflow/seed_data/`; cu `--check` doar verifică.
- **`map/README.md`, „Ghid de integrare”:** câte o rețetă pentru backend, iOS, web, MCP și simulator, cu codul rulat pe fișierele reale, tabelul categoriilor și limita: un stand de 5 m nu poate fi geofence.
- **Teste:** 93 în total, cu 13 mai multe.
- **Alegeri:** coloana `footprint_m` păstrează numele din GeoJSON (cererea spunea `footprint`), iar `legend_section` a intrat în liste, pentru că același semn apare în mai multe secțiuni ale legendei. În CSV, `footprint_m` este scris ca JSON, `[17.0, 30.0]`. Fișierul CSV este UTF-8 fără BOM; Excel pe Windows îl deschide corect doar prin „Import”.

## 12 decembrie 2026: harta detaliată, cu puncte de interes

**Stare:** gata, cu teste. Echipa a cerut pe hartă „toate zonele de activare, toaletele, standul Red Bull și standurile celorlalți comercianți”. Tot ce apare pe harta oficială și lipsea din harta demo a intrat ca puncte de interes: 177.

Ce s-a adăugat:

- **Un fel nou de element.** Un tabel `[[pois]]` în `map/demo-map.toml`, un element `Point` cu `kind: "poi"` în GeoJSON și un marcaj în desen, cu semnul din legenda oficială și cu lista pe secțiunile legendei alături. Proprietăți: `id`, `name`, `category`, `zone_id` (zona care îl conține sau `perimetru`, calculată din poziție) și, opțional, `brand`, `legend`, `legend_section`, `footprint_m`.
- **Opt categorii:** `toilet` 3, `food` 53, `drink` 31, `shop` 29, `activation` 23, `attraction` 13, `service` 20, `medical` 5.
- **Red Bull** este semnul „U” din legenda Parteneri și apare în trei locuri: în grupul de activări de lângă roata panoramică, în grădinile de deasupra Arenei și pe bulevardul de est.
- **Toaletele** sunt trei grupuri: în spatele Berăriei, la capătul de est al bulevardului de nord și în Arena.
- **Standurile comercianților:** cele 48 din Food Corner (53 de puncte, pentru că cinci apar în două locuri), cele 8 cafenele și baruri cu nume (10 puncte), cele 27 de pe Fashion Street și cele 21 de baruri fără nume.
- **Partenerii:** toate cele 22 de litere din legendă, 24 de puncte.
- **Reguli noi în validare:** id unic în toată harta, categorie cunoscută, punctul stă în perimetru și la cel puțin 1 m de marginea oricărei zone, `zone_id` corespunde poziției, două puncte stau la cel puțin 2 m unul de altul, iar toaletele și standurile stau la cel mult 40 m de o alee sau de o zonă.
- **Nimic din ce exista nu s-a schimbat:** cele 9 zone, 3 porți, 3 senzori, perimetrul, cele 32 de noduri, cele 33 de segmente și ancora sunt aceleași. În GeoJSON, rândurile vechi sunt identice; s-au schimbat doar versiunea hărții (2 → 3) și virgula de după ultimul segment.
- **Teste:** 80 în total, cu 25 mai multe: numărul pe categorii, fiecare semn din legendă, Red Bull și toaletele, id-urile, `zone_id` față de geometrie, fiecare regulă nouă, exportul și dus-întorsul prin GeoJSON, desenul și lista din `map/README.md`, care trebuie să corespundă hărții.

### Cum au fost citite și verificate pozițiile

Legenda a fost citită din imaginea oficială (3840 × 2016 px) mărită de două ori; toate intrările ei sunt lizibile. Harta a fost parcursă în zece decupaje mărite, cu o grilă de 100 px, iar porțiunile dese au fost reluate la mărire de 3–6 ori. Fiecare semn a fost trecut din pixeli în metri cu aceeași scară ca zonele, 0,296 m pe pixel. La sfârșit, toate cele 177 de puncte au fost desenate peste imaginea oficială și comparate unul câte unul: fiecare cade pe semnul lui, cu o abatere de 1–2 m. Imaginea și decupajele nu sunt în repo.

### Ce nu s-a putut citi sau plasa

- Două semne roz de lângă Muzeul Planetelor, „I” și „W”, nu au nicio intrare în legenda Parteneri. Nu au fost puse pe hartă.
- „Check-in” este în legendă, dar pictograma lui nu apare nicăieri în complex.
- Pizza Mafia este în legendă și la Food Corner, și la Music Spot, cu același număr 17. Cele două semne „17” de pe hartă sunt trecute ca standuri de mâncare; nu se poate spune care este locul cu muzică.
- Trei puncte mici poartă pictograma „Spital”; au rămas cu numele din legendă, deși sunt probabil puncte de prim ajutor.
- Barul de lângă heliport este în afara perimetrului, iar a doua tiroliană, de la Scena centrală spre Magazin Lidl, nu are semn în legendă.

### Alegeri făcute

| Alegere | De ce |
| --- | --- |
| Puncte, nu zone | Un stand are 3–6 m, iar GPS-ul greșește cu 5–15 m. Un geofence pe un stand ar da cifre inventate |
| Nicio zonă nouă | Grupul de activări de lângă roata panoramică (11 activări, roata și trei standuri) are 73 × 48 m și ar încăpea ca zonă. O zonă nouă cere însă un nod de intrare și o alee, schimbă destinațiile motorului de simulare și ar sta lipită de aleea de vest, la sub 6 m de axul ei. Rămâne de hotărât de echipă |
| Câte un punct pentru fiecare apariție pe hartă | Red Bull și 5 To Go apar de trei ori, cinci standuri de mâncare de două ori. Id-urile sunt numerotate: `partener-red-bull`, `-2`, `-3` |
| Un grup de automate lipite este un singur punct | Cele patru automate de top-up de la intrarea de vest și cele patru de lângă toaleta de nord |
| `brand` doar la parteneri și la locurile „by” un partener | La standurile comercianților, numele este chiar comerciantul |
| „La îndemână” înseamnă cel mult 40 m de o alee sau de o zonă, doar pentru toalete și standuri | Toaleta de vest este la 56 m de cea mai apropiată alee din graf, dar la 16 m de Berărie; Magazin Lidl este la 66 m de o alee și la 30 m de Scena centrală. Al doilea punct al sistemului de garanție este la 54 m de orice; serviciile nu intră sub regulă |
| Numele sponsorilor apar acum pe hartă | Intrarea despre harta refăcută spunea „fără sponsori”. Cererea echipei îi aduce ca puncte de interes; numele zonelor au rămas cele oficiale, fără sponsori |
| Versiunea hărții a trecut de la 2 la 3 | Conținutul s-a schimbat, chiar dacă doar prin adăugare |

### De făcut de către celelalte echipe

- **Contracte** (PR separat, direct în `main`). Azi `GET /v1/events/{event_id}/zones` întoarce doar `perimeter` și `zone`, iar `ZoneFeature.geometry` este un poligon. Este nevoie de:
  1. un endpoint nou, `GET /v1/events/{event_id}/pois` (`getPois`), cu filtre opționale `category` și `zone_id`. Nu se extinde `/zones`: clienții generați îl decodează ca poligoane;
  2. schemele `PoiCollection`, `PoiFeature`, `PointGeometry` și `PoiProperties`. Obligatorii: `kind` (doar `poi`), `id` (`Slug`), `name`, `category`, `zone_id` (`Slug`, id-ul unui element din `/zones`). Opționale: `brand`, `legend`, `legend_section` (text) și `footprint_m` (două numere pozitive);
  3. tipul `PoiCategory`, listă închisă: `toilet`, `food`, `drink`, `shop`, `activation`, `attraction`, `service`, `medical`;
  4. în `contracts/README.md`, secțiunea „Zone”: punctele de interes nu sunt zone, nu apar ca `zone_id` în `zone_enter` sau `zone_exit` și au id unic în toată harta. Schema evenimentelor de locație nu se schimbă;
  5. opțional, o unealtă MCP care caută puncte după nume, marcă, categorie sau zonă, în `contracts/mcp/tools.src.yaml`;
  6. dacă echipa vrea cifre pentru parteneri, un agregat nou de trafic în apropiere pe grupuri de puncte, cu raza de cel puțin 25 m. Nu „vizite la stand”.
- **Backend:** încarcă elementele `poi` din `map/demo-map.geojson` odată cu zonele și le servește. Cifrele unei zone se leagă de punctele din ea prin `zone_id`. Copia hărții din `backend/festflow/seed_data/` a fost adusă la zi în același PR, pentru că `tests/test_content.py` cere să fie identică cu originalul; încărcarea de azi ia din ea doar perimetrul și zonele, deci nu se schimbă nimic în API.
- **Aplicația iOS:** un strat de puncte pe ecranul cu harta, cu pictograma după `category`. Fără geofence-uri și fără evenimente pentru puncte.
- **Panoul web:** un strat de puncte, cu filtru pe categorie și pe marcă.
- **Simulatorul:** telefoanele virtuale merg spre zone, iar punctele nu schimbă zonele, aleile sau porțile. Un motor care vrea opriri la un punct ia nodul de alee cel mai apropiat de el (rețeta este în `map/README.md`).

### Observații despre harta existentă, lăsată neschimbată

- Conturul zonei The Fool este mai larg decât clădirea. La Balci, Sex Shop by Love Beach și două baruri cad în el, deci într-o zonă cu bilet, deși pe harta oficială par să fie în fața sălii.
- Zona `food-corner` nu este „Food Corner” din legendă. Legenda numește așa toate standurile de mâncare din complex: din cele 53 de puncte ale secțiunii, doar 23 sunt în zonă, iar 28 sunt pe promenadă, cele mai multe pe bulevardul de nord. Zona mai cuprinde 23 dintre cele 27 de magazine de pe Fashion Street. Cifrele zonei nu sunt deci cifrele „standurilor de mâncare”.
- Șirul de standuri de pe bulevardul de nord și cele din jurul terenurilor de sport nu țin de nicio zonă: timpul petrecut acolo se vede doar ca timp pe promenadă.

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
