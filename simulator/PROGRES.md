# Progres: simulator

Jurnalul de lucru al domeniului `simulator/`. Cele mai noi intrări sunt sus.

## 12 decembrie 2026: dispecerul automat și provocările

**Stare:** gata în motor, cu teste. Pagina care le arată vine separat (ramura de interfață). Cu dispecerul oprit, seara este neschimbată: seara de aur dă aceleași cifre.

Ce face acum simulatorul:

- **Vede unde e nevoie de personal**, la fiecare 30 de secunde simulate: culoare la porți (după coadă și după sosirile așteptate în următoarele cinci minute), securitate în zone după mărimea mulțimii, stewarzi pe aleile blocate, medici sau securitate la incidente. Nevoile și scorul se calculează și cu dispecerul oprit.
- **Mută singur personalul**, când setarea `dispatcher` este pornită. Regulile sunt în `README.md`: rolul potrivit și drumul cel mai scurt, niciun post lăsat sub nevoia lui, timp minim la post, cei trimiși de mână rămân pe loc. Fiecare mutare apare în jurnal cu motivul ei.
- **Primește provocări** din pagină sau din scenariu: urgență medicală, incident de securitate, val la o poartă, mulțime spre o zonă, personal redus, poartă blocată. Fiecare se încheie cu „rezolvată” sau „pierdută”.
- **Scenariul „Seară cu provocări”** (`scenarios/seara-provocari.toml`) pornește dispecerul și îi dă șapte provocări la ore fixe.

### Cât ajută dispecerul

| Situație | Fără dispecer | Cu dispecer |
| --- | --- | --- |
| Val de 1.500 de oameni în 5 minute la Acces rapid Vest, cu un om la poartă și opt în patrulare | Coada dispare după 20 min 30 s; cea mai lungă așteptare 15 min; provocare pierdută | Primii oameni sunt trimiși în aceeași clipă, iar primul ajunge după 2 min; coada dispare după 9 min; cea mai lungă așteptare 5,1 min; provocare rezolvată |
| Urgență medicală de gravitate 2 la Berărie, cu medicii în zonele cu scenă | Pierdută: nimeni nu ajunge în 6 minute | Rezolvată în 11 min 42 s; primul medic ajunge după 3 min 25 s, iar amândoi se întorc apoi la posturile lor |
| „Seară cu provocări”, toată seara | 2 rezolvate, 5 pierdute; 2.352 de minute-om descoperite | 7 rezolvate, 0 pierdute; răspuns mediu 136 s; 104 minute-om descoperite; 89 de mutări |
| „Seara demo”, fără provocări | 1.535 de minute-om descoperite | 40 de minute-om descoperite, cu 34 de mutări în toată seara |
| „Seară plină”, 15.000 de oameni, porți lente | 7.646 de minute-om descoperite; cea mai lungă așteptare 25 min 41 s | 939 de minute-om descoperite; cea mai lungă așteptare 21 min 35 s: personalul nu ajunge pentru porți atât de lente |

Un „minut-om descoperit” este un minut simulat în care a lipsit un om dintr-un loc unde era nevoie de el.

### Alegeri făcute

| Alegere | De ce |
| --- | --- |
| Nevoile se calculează pe o grilă fixă de 30 de secunde simulate | Aceeași seară la orice viteză de redare; verificat în teste și cu timpul tăiat neregulat |
| Dispecerul vede sosirile din următoarele cinci minute | În sistemul real acesta este rolul prognozei din ETA. Aici motorul știe cine este pe drum, deci prognoza lui este perfectă; cea reală nu va fi |
| Un post nu este lăsat sub nevoia lui; doar un incident poate lua un om de la o acoperire clar mai puțin gravă | O urgență medicală sau un conflict nu pot aștepta; restul mutărilor nu trebuie să creeze o gaură ca să astupe alta |
| Timp minim la post (5 minute de la sosire) și un prag mai lejer pentru plecare decât pentru chemare | Fără ele, personalul ar face naveta la fiecare fluctuație. În „Seara demo” un om este mutat cel mult de 6 ori în 13 ore |
| Personalul care răspunde la un incident merge de 1,8 ori mai repede | Altfel medicii nu ar ajunge la timp dintr-un capăt în altul al complexului |
| Un om de securitate la 600 de vizitatori, minimum un om la fiecare poartă deschisă | Presupuneri pentru demo, schimbabile din setările „Dispecer” |
| O provocare închisă de mână apare ca rezolvată, dar nu intră în scor | Scorul judecă doar ce a rezolvat sau a pierdut dispecerul |
| Un steward pe o alee blocată mărește viteza de mers cu un sfert | Efectul trebuie să existe, ca mutarea să conteze, dar să rămână modest |

### Limite de știut

- Dispecerul mută doar personal. Nu închide porți, nu schimbă capacități și nu redirecționează vizitatori; acestea rămân ale operatorului.
- Nevoia de la Poarta Arenei se bazează doar pe coada văzută, fără prognoză: nu există o evidență a celor care se îndreaptă spre Arena.
- Cu personal prea puțin, nevoile cele mai grave sunt acoperite întâi, iar restul rămân descoperite și se văd în `staffing.needs`.
- La „Personal redus” și „Poartă blocată” nu răspunde nimeni anume, deci `responders` este gol; rezultatul se judecă după nevoile rămase descoperite, respectiv după așteptarea la celelalte porți.
- Cifrele din tabel sunt ale motorului; pagina nouă nu a fost încă rulată pe motorul cu dispecer.

## 12 decembrie 2026: motorul de simulare și camera de control

**Stare:** merge cap-coadă, cu teste. O seară de 6.000 de oameni se simulează în 9 secunde, iar una de 15.000 în 22, deci motorul ține fără probleme viteza de 720×.

Ce există acum:

- **Motorul** (`src/festflow_sim/engine/`): sosiri după favoriți, cozi la porți, mers doar pe alei, grupuri care decid împreună, zone cu capacitate, aglomerație pe alei, personal, marionete, valuri adăugate de mână și incidente. Descrierea este în `README.md`.
- **Telefoanele virtuale** aplică regulile aplicației pe poziții cu eroare GPS și produc evenimentele din contract (`zone_enter`, `zone_exit`, `location`, `approach`), validate în teste cu schemele din `contracts/schemas/`. Senzorii virtuali numără toate trecerile prin cele trei porți.
- **Camera de control** (`uv run festflow-sim run`, apoi `http://127.0.0.1:8765`): harta live, setări, unelte de intervenție, inspecție și grafice. Protocolul este în `PROTOCOL.md`.
- **Trimiterea la API** (`--publish`): înregistrează telefoanele, pune ceasul evenimentului, trimite loturi de cel mult 1.000 și ține o coadă până la confirmare. La o cădere de rețea simulată, evenimentele telefoanelor așteaptă și pleacă după aceea. Este testată doar cu un API fals, pentru că ingestia din backend nu există încă.
- **Programul** zilei 3 de la Beach, Please! 2025 este în `data/lineup.toml`. Punctul din `docs/01-semifinala.md` cere toate cele patru zile, deci rămâne nebifat.
- **Patru scenarii** în `scenarios/`: seara demo (6.000 de oameni, o rețea căzută la 21:30, A$AP Rocky întârziat cu 15 minute), o seară mică, una plină cu porți lente și un teren gol pentru lucru de mână.
- **Teste:** 124 în total. Pe lângă cele 55 ale hărții: aceeași sămânță dă aceeași seară, indiferent de cum este tăiat timpul; o seară întreagă rămâne consistentă și se golește; oamenii rămân pe alei și nu depășesc viteza; regulile telefonului, verificate cu o marionetă; fiecare comandă; livrarea către API; seara de aur.

### Ce arată simulatorul despre măsurătoare

Numărul de telefoane cu vizită confirmată într-o zonă iese mai mic decât adevărul, iar diferența crește la zonele mici. În scenariul „Seară plină”, pe media a șapte momente între 21:00 și 01:10, estimarea din telefoane a ieșit cu 10 % sub adevăr în Nibiru Arena, cu 12–13 % la Hype Play și Muzeul Planetelor și cu 21–24 % la Berărie, Space Theatre și The Fool. Cauza este regula de 2 minute continue: la marginea unei zone de 40–60 m, o singură poziție căzută în afară repornește cronometrul. Imediat după un val de intrări, estimarea rămâne în urmă cu câteva minute. Backend-ul trebuie să țină cont de asta la ocuparea pe zone; camera de control arată diferența pe fiecare zonă.

### Alegeri făcute

| Alegere | De ce |
| --- | --- |
| Motor pe evenimente, fără pași de timp | Rezultatul nu depinde de viteza de redare, iar o seară întreagă se calculează în secunde |
| Camera de control este separată de panoul de staff | Arată oameni individuali și adevărul din simulare; panoul de staff arată doar agregate, din ce ajunge la backend |
| Pagina este JavaScript simplu, fără pas de build și fără nimic din internet | Merge și dacă internetul de la hackathon cade |
| O singură dependență nouă, `websockets` | Același port servește pagina și fluxul live |
| Telefonul ia o poziție la 15 secunde | Regula „două puncte consecutive în afară” are nevoie de puncte mai dese decât cele trimise la 1–2 minute |
| Senzorii trimit ferestre de 5 minute, mai scurte la viteze mici | Contractul cere cel puțin o citire la 20 de secunde reale |
| Cei 5 % care nu mai vin nu trimit niciun semnal | Corespunde stării „Neplecat” din prognoză |
| Personalul nu trimite evenimente | Nu sunt vizitatori; ar strica cifrele |
| Capacitățile, popularitatea artiștilor și duratele șederilor | Presupuneri pentru demo, ușor de schimbat din setări și din `data/lineup.toml` |

### De hotărât sau de făcut de către echipă

- **Backend, blochează legarea:** la 12 decembrie, ora 13:30, backend-ul din `main` are `POST /v1/location-events`, dar îi lipsesc `PUT /v1/simulation/clock`, `POST /v1/simulation/devices` și `POST /v1/sensor-readings`. Simulatorul pune întâi ceasul și înregistrează telefoanele, deci cu `--publish` rămâne să reîncerce până apar aceste trei apeluri; evenimentele unor telefoane neînregistrate ar fi oricum respinse.
- **Backend:** când există cele trei apeluri, de rulat simulatorul cu `--publish` pe backend. Rămâne de făcut citirea țintelor marionetelor din `GET /v1/simulation/puppets`, ca marioneta să poată fi trasă și din panoul de staff.
- **Backend:** `POST /v1/simulation/reset` este apelat la repornirea rulării doar cu `--publish --reset-api`, ca să nu șteargă din greșeală datele altcuiva de pe serverul comun. Fără el, vizitele rămase deschise din rularea veche rămân în backend.
- **Backend:** cât simularea stă în pauză, senzorii virtuali nu trimit nimic, deci după 60 de secunde reale apar cu `no_data`. Ceasul evenimentului stă pe loc și o fereastră de zero secunde nu este o citire validă.
- **Contracte** (PR separat): în `contracts/`, „Scena centrală” este dată ca nume de scenă pentru `arena`, iar pe hartă este zona separată `scena-centrala`. Întrebarea din demo despre „Scena centrală” va primi cifra altei zone decât cea din panou.
- **Harta:** aleea de sud trece la 5–9 m de The Fool, Arena și Hype Play, deci telefoanele celor care merg pe ea raportează uneori poziții în zone cu bilet. Camera de control le numără la „Fals”.

### Verificarea independentă a motorului

O verificare independentă, cu context curat, a rulat mii de comenzi la întâmplare pe mai multe scenarii și semințe, a recitit fluxul de evenimente telefon cu telefon și a recalculat cifrele din pagină din starea brută. Evidențele motorului au rezistat la tot: nicio verificare de consistență picată și nicio excepție. A găsit însă două defecte grave în trimiterea către API și câteva de comportament. Toate sunt reparate și au teste, iar a doua trecere a verificării le-a confirmat reparate, fără regresii:

| Defect | Reparația |
| --- | --- |
| Repornirea în timp ce un lot era pe drum ștergea din coadă evenimentele rulării noi | Loturile poartă numărul rulării; un lot vechi nu mai scoate nimic din coada nouă |
| Cu `--publish`, seara ieșea alta decât fără, și depindea de viteza de redare | Id-urile evenimentelor au generator propriu, separat de cel al deciziilor |
| La viteze mari, evenimentele scăpau în timpul căderii de rețea | Coada offline este acum în motor, pe timpul simulat |
| Oamenii stăteau la coadă ore întregi la poarta închisă a Arenei sau la Arena plină | O poartă închisă face zona de neales; cine o găsește plină sau închisă își schimbă planul |
| Cei trimiși spre ieșire rămâneau blocați dacă poarta lor se închidea | Își aleg altă poartă deschisă; dacă nu e niciuna, așteaptă și pleacă la prima deschisă |
| Marioneta apărea în afara zonei și lipsea din numărul de telefoane | Zona marionetei vine din geometrie, iar telefonul ei intră la numărătoare |
| După o repornire, evenimentele rulării noi puteau pleca înaintea înregistrării telefoanelor ei | Fiecare trecere de trimitere o ia de la capăt la o rulare nouă: golire (dacă e cerută), ceas, telefoane, senzori, evenimente |
| O cădere de rețea încă activă la sfârșitul serii își păstra evenimentele | La 06:30 căderea se încheie și coada offline pleacă |
| Loturile refuzate cu 404 sau 409 erau aruncate | Se aruncă doar cele cu 422, ca în contract |
| O comandă refuzată aplica totuși câmpurile valide; id-uri cu tip greșit dădeau eroare internă | Comenzile validează tot înainte să schimbe ceva |
| Puncte de locație trimise înainte de confirmarea intrării în perimetru; goluri de până la 135 s | Punctele pleacă doar după confirmare, la 60–120 s |
| Arena putea trece cu câțiva oameni peste capacitate; cei întârziați intrau și după închidere | Capacitatea se verifică din nou la trecerea porții; după 06:00 nu mai intră nimeni din scenariu |

Rămase cum sunt, cu bună știință: senzorii tac în pauză (vezi mai sus), iar cifrele „în 5 minute” acoperă cinci minute întregi plus minutul în curs.

### Găsit la a doua verificare a hărții

Verificarea independentă a hărții refăcute a trecut, fără blocaje. Rămân de reparat: testul de dus-întors pică dacă ancora se mută (rotunjirea la 7 zecimale față de toleranța de 1 cm), testul de așezare acceptă o hartă deplasată cu 40 m, iar exemplele din `contracts/` pomenesc încă nume și id-uri din prima hartă. Imaginea hărții oficiale este acum în `.gitignore`.

### Ce urmează

1. Rularea pe backend-ul real, cu `--publish`, imediat ce există ingestia.
2. Marioneta trasă din panoul de staff.
3. Programul complet, pe patru zile, dacă backend-ul îl cere din același fișier.
4. Reparațiile de la verificarea hărții.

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
