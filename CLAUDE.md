# Plan aplicație evenimente — demo Nibiru

Dec 11, 2026 · @Andrei

## Rezumat și ipoteze

Construim un demo funcțional cap-coadă: o aplicație iOS pentru vizitatori, un backend și două panouri web (staff și admin). Sistemul transformă locația telefoanelor în date operaționale: cine vine și când, câți oameni sunt înăuntru, cât stau și unde.

Nibiru e exemplul potrivit pentru că are exact cele două tipuri de public din cerință: o promenadă deschisă publicului larg și locații cu acces pe bază de bilet, precum Nibiru Arena, unde au loc festivalurile ([program Nibiru](https://zilesinopti.ro/nibiru/)).

Decizii deja luate și ce implică:

| Decizie | Ce înseamnă pentru plan |
| --- | --- |
| Demo pentru echipa Nibiru, la un hackathon | Nu avem acces la datele lor. Biletele, vizitatorii și mișcarea sunt simulate de noi, pe o hartă demo construită după modelul Nibiru. Aplicația se instalează direct pe telefoanele noastre, fără App Store. |
| Doar GPS și geofencing în aplicație | Zonele trebuie să aibă cel puțin 30–40 m lățime. Două baruri lipite devin o singură zonă. |
| Senzori de prezență la intrări, unul la demo | Integrare separată, direct în backend și în panoul de staff. Aplicația nu știe de ei și nu depinde de ei. |
| SwiftUI nativ | Doar iPhone, iOS 17 sau mai nou. Android rămâne în afara demo-ului. |
| Fără roluri în demo | Un singur cont vede tot: partea de staff, partea de admin și serverul MCP. |
| MCP pentru client | Echipa Nibiru întreabă din propriul Claude tot ce se vede în panouri. |
| Backend pe Mac mini M4 cu Omarchy Linux (ARM) | Imagini Docker arm64 și un tunel HTTPS public, prin care ajung la server telefoanele și Claude. |
| Agenți complet autonomi | Niciun PR nu așteaptă aprobare umană. Siguranța vine din verificare independentă, teste de aur și revenire automată. |
| Vizitatorul nu primește recompense | Beneficiul lui rămâne în aplicație: statistici personale și informații despre aglomerație. |
| Stack-ul propus este acceptat | FastAPI, PostgreSQL cu PostGIS, Redis, Next.js, SwiftUI. |

O limită care trebuie spusă din prima: datele vin doar de la vizitatorii care au aplicația și au acceptat localizarea. Sistemul măsoară un eșantion și îl extrapolează, nu numără fiecare om.

## Planul pentru semifinală: 10 ore

În 10 ore nu se construiește tot planul. Se construiește un singur fir cap-coadă care se vede: telefoane care se mișcă pe hartă, cifre care se schimbă live, o prognoză a orelor de vârf care se confirmă pe parcurs și Claude care răspunde cu aceleași cifre. Restul documentului rămâne planul pentru finală și după.

### Ce intră și ce se amână

| Piesă | Varianta de semifinală | Rămâne pentru finală |
| --- | --- | --- |
| Hartă și zone | Harta demo fixă, ca GeoJSON în repo | Editorul de zone din admin |
| Eveniment și program | Un eveniment ipotetic, cu programul Beach, Please! 2025 de pe Main Stage încărcat dintr-un fișier | Editarea programului din admin |
| Simulator | Scris în Python, lângă backend: telefoane virtuale cu bilet și favoriți, pe alei, o seară accelerată, marioneta trasă cu mouse-ul | Varianta Swift, cu `LocationCore` comun cu aplicația |
| Backend | Ingestie, vizite, ocupare pe zonă, timp petrecut, bilet sau promenadă, preferințe; acces cu un token fix | Conturi, bilete semnate |
| Panou | O singură pagină: harta live, contoare pe zone, cele trei curbe ale serii, cardurile pe artist, marioneta | Panoul de admin, rapoartele |
| MCP | Șase unelte de citire: ocupare, timp pe zonă, sosiri, ore de vârf și prognoza pe artist, bilet sau promenadă, calitatea datelor | Paritatea completă, uneltele de acțiune |
| Aplicația iOS | Trei ecrane: scanarea biletului, programul cu alegerea artiștilor, harta cu statisticile mele; trimite evenimente reale și ETA, cu o coadă offline simplă | Atracții cu galerie, setări, coadă offline robustă |
| Predicție | Ore de vârf din preferințe, corectate live cu ETA; un card pe artist | Calibrare pe date reale, intervale de încredere |
| Senzor | Un endpoint care primește treceri și un contor în panou; senzori virtuali din simulator, cel real dacă e gata | Puntea, direcția, calibrarea |
| Agenți și CI | Agenți Fable pe taskurile complexe și agenți Opus 5.5 pe rest, pe directoare separate, cu verificare încrucișată și CI cu lint, teste și scenariul de aur | Coada de merge, arbitrul, pipeline-ul de noapte |

Cea mai mare tăietură este simulatorul: la semifinală, telefoanele virtuale nu rulează același cod ca iPhone-ul, ci produc același format de evenimente. Este suficient pentru demo și elimină riscul de a porni Swift pe Linux sub presiune.

### Baza din seara asta

În seara asta merită făcut tot ce blochează, nu ce se construiește: conturi, certificate, DNS, permisiuni. Înainte de orice, verifică dacă regulamentul permite cod scris dinaintea startului; dacă nu, rămân doar punctele de infrastructură.

- [ ] Repo cu structura de directoare și contractele: formatul evenimentelor, endpoint-urile, schemele uneltelor MCP
- [ ] Harta demo ca GeoJSON: zone, alei, porți, senzori
- [ ] Programul Beach, Please! 2025 de pe Main Stage ca fișier de date
- [ ] Docker Compose pe Mac mini: un API care răspunde, PostgreSQL cu PostGIS, Redis, o pagină web goală
- [ ] Tunelul Cloudflare cu cele două adrese, verificat de pe un telefon cu date mobile
- [ ] Proiectul web cu Tailwind, shadcn/ui, variabilele de temă și scheletul de dashboard instalate
- [ ] Proiectul Xcode gol, instalat pe ambele iPhone-uri, cu permisiunea de localizare „Întotdeauna” acordată
- [ ] Un server MCP cu o singură unealtă, adăugat în Claude și apelat o dată
- [ ] CI minim, verde

### Cele 10 ore

| Interval | Ce se construiește | Ce trebuie să meargă la final |
| --- | --- | --- |
| Orele 0–2 | Ingestia, simulatorul minimal, harta live în panou; în aplicație, scanarea biletului și programul | Puncte care se mișcă pe hartă; un bilet scanat arată programul |
| Orele 2–4 | Vizite, timp petrecut pe zonă, ocupare, bilet sau promenadă, marioneta; alegerea artiștilor în aplicație și în simulator | Muți un telefon și cifrele se schimbă pe loc; preferințele ajung în backend |
| Orele 4–6 | Curba prezisă din preferințe; ETA de la telefoanele pe drum; aplicația iOS trimite evenimente reale | Graficul arată vârfurile serii înainte să sosească cineva; un iPhone apare pe hartă |
| Orele 6–8 | Corecția cu ETA, cardurile pe artist, uneltele MCP, contorul de senzor | Prognoza se mișcă atunci când telefoanele întârzie; Claude răspunde cu cifra din panou |
| Orele 8–9 | Scenariul de demo, căderea de rețea, eticheta „date simulate”, finisaje vizuale | Demo-ul rulează cap-coadă fără intervenții |
| Orele 9–10 | Cod înghețat, două repetiții, înregistrare video de rezervă | Nimic nou nu mai intră după ora 9 |

Regula care ține planul în picioare: la fiecare două ore, `main` conține un demo care merge. Dacă un interval întârzie, se taie din ce urmează, nu din ultima oră de repetiții.

### Taskuri și modele

Taskurile complexe merg la agenți Fable (`claude-fable-5-2`), restul la agenți Opus 5.5 (`claude-opus-5-5`). Un task este complex dacă îndeplinește cel puțin una dintre condiții:

- de el depind alte componente: contracte, formatul datelor, decizii de arhitectură;
- poate trece testele și totuși să dea cifre greșite: vizite, timp petrecut, prognoză, scalare;
- ține stare sau timp: motorul de simulare, localizarea în fundal, coada offline;
- atinge mai multe directoare sau leagă componentele între ele.

Tot ce are o specificație clară și stă într-un singur director merge la Opus 5.5. Un task Opus care pică verificarea de două ori trece automat la Fable.

| Nr. | Task | Model | Când |
| --- | --- | --- | --- |
| 1 | Planificare, împărțirea în taskuri, arbitraj | Fable | Tot timpul |
| 2 | Contractele: formatul evenimentelor, endpoint-urile, schemele MCP | Fable | Seara asta |
| 3 | Structura repo-ului, Docker Compose, CI minim | Opus 5.5 | Seara asta |
| 4 | Harta demo ca GeoJSON și programul ca fișier de date | Opus 5.5 | Seara asta |
| 5 | Proiectul web cu temă, componente și scheletul de dashboard | Opus 5.5 | Seara asta |
| 6 | Proiectul Xcode gol și serverul MCP cu o unealtă | Opus 5.5 | Seara asta |
| 7 | Motorul de simulare: mers pe alei, timp accelerat, comportament după favoriți, abateri | Fable | Orele 0–4 |
| 8 | Ingestia și modelul de date | Opus 5.5 | Orele 0–2 |
| 9 | Harta live în panou: zone colorate, puncte care alunecă | Opus 5.5 | Orele 0–2 |
| 10 | În aplicație: scanarea biletului, programul, alegerea artiștilor | Opus 5.5 | Orele 0–4 |
| 11 | Vizite, timp petrecut, ocupare, bilet sau promenadă | Fable | Orele 2–4 |
| 12 | Marioneta și fluxul live către panou | Opus 5.5 | Orele 2–4 |
| 13 | În aplicație: localizare în fundal, zone, ETA, coadă offline | Fable | Orele 2–6 |
| 14 | Prognoza: curba din preferințe, corecția cu ETA, datele pentru cardurile pe artist | Fable | Orele 4–8 |
| 15 | Graficul cu trei curbe, cardurile pe artist, tabelul zonelor | Opus 5.5 | Orele 4–8 |
| 16 | Uneltele MCP de citire, peste serviciile existente | Opus 5.5 | Orele 6–8 |
| 17 | Endpoint-ul de senzor, contorul din panou, senzorii virtuali | Opus 5.5 | Orele 6–8 |
| 18 | Scenariul de aur cu valorile așteptate și scenariul de demo, cu căderea de rețea | Fable | Orele 6–9 |
| 19 | Finisaje vizuale și eticheta „date simulate” | Opus 5.5 | Orele 8–9 |

Șapte taskuri merg la Fable și douăsprezece la Opus 5.5. Taskurile 7, 11 și 14 sunt în lanț și formează drumul critic, deci pornesc primele și nu așteaptă după nimic altceva.

Verificarea se face încrucișat: taskurile Opus sunt verificate de alt agent Opus, iar taskurile Fable și tot ce ține de cifre sunt verificate de un agent Fable cu context curat.

## Prognoza orelor de vârf

Orele de vârf se prezic din două surse care se corectează una pe alta: artiștii aleși la înregistrarea biletului spun când vrea omul să fie acolo, iar ETA-ul spune când ajunge de fapt. Aceasta este piesa centrală a demo-ului.

### Ce face vizitatorul în aplicație

1. Scanează codul QR al biletului. Biletul se leagă de cont și de eveniment.
2. Aplicația îi arată programul acelui eveniment, pe scene și ore.
3. Bifează artiștii care îl interesează și își alege favoritul principal.
4. Primește „seara mea”: la ce oră începe primul lui favorit și când ar trebui să plece ca să ajungă la timp.

Pasul 4 este și motivul pentru care vizitatorul acceptă urmărirea de la distanță: aplicația îi spune dacă ajunge la timp.

### Programul de exemplu: Beach, Please! 2025, Main Stage

Demo-ul încarcă programul anunțat pentru Main Stage la Beach, Please! 2025, toate cele patru zile, 10–13 iulie ([programul pe zile](https://www.euronews.ro/articole/beach-please-2025-bilete-line-up-program-pe-zile-check-in-plata-reguli)). Seara rulată în demo este ziua 3, 12 iulie. Momentele „Special Performance” sunt lăsate deoparte, iar rolurile din ultima coloană sunt presupunerile noastre pentru simulare, nu date reale de audiență.

| Oră | Artist | Rol în simulare |
| --- | --- | --- |
| 18:00 | Badd G | Deschidere, public puțin |
| 18:30 | Candyboii | Incinta începe să se umple |
| 19:05 | Killa Fonic | Primul val de sosiri |
| 20:10 | Oscar | Creștere constantă |
| 21:10 | NAV | Primul artist internațional al serii |
| 22:25 | Lil Tecca | Vârf intermediar |
| 00:00 | A$AP Rocky | Cap de afiș, vârful serii |
| 01:30 | Lil Baby | Al doilea vârf: câți rămân după capul de afiș |
| 02:45 | Albert NBN | Începe golirea |
| 03:20 | NLE Choppa | Public de noapte |
| 04:05 | Lil Pump | Testul pentru personalul de noapte: câți mai sunt după ora 4 |
| 05:00 | IAN | Închidere, curba de golire |

Seara trece de miezul nopții, deci prognoza lucrează pe „seara evenimentului”, de la 18:00 la 06:00, nu pe zile calendaristice.

### Cum se calculează

**Înainte de eveniment, din preferințe.** Fiecare vizitator cu bilet primește o fereastră probabilă de prezență: de la 30 de minute înainte de primul favorit până la 20 de minute după ultimul. Cele două valori sunt de pornire și se pot schimba din admin. Ferestrele adunate dau curba așteptată a publicului, pe intervale de 15 minute, și vârfurile ei. Sosirile așteptate la porți sunt începuturile acestor ferestre.

**În ziua evenimentului, cu ETA.** Pentru fiecare artist, cei care l-au ales se împart în trei stări, iar prognoza se reface la fiecare minut:

| Stare | De unde știm | Cum intră în prognoza de la ora de start |
| --- | --- | --- |
| Înăuntru | Telefonul e în perimetru | Numărat integral |
| Pe drum | Telefonul a trecut un prag de distanță și are ETA | Numărat dacă ETA cade înainte de start; altfel mutat în intervalul în care ajunge |
| Neplecat | Niciun semnal încă | Numărat parțial, cu rata de prezență de bază |

Rezultatul se înmulțește cu factorul de scalare, pentru că nu toți cei cu bilet au aplicația.

### Ce arată panoul și MCP-ul

- **Trei curbe pe același grafic:** publicul prezis din preferințe, prognoza corectată cu ETA și ocuparea măsurată. Diferența dintre ele este dovada că sistemul învață din ce se întâmplă.
- **Un card pe artist:** câți l-au ales, câți sunt înăuntru, câți sunt pe drum și ajung la timp, câți întârzie, câți nu au plecat.
- **Ore de vârf la porți:** intervalele cu cele mai multe sosiri așteptate, cu personalul recomandat.
- **Alerte de abatere:** de exemplu, mulți fani ai capului de afiș au ETA după ora de start, deci vârful de la porți se mută mai târziu.

### Cum se dovedește în demo

Simulatorul dă fiecărui telefon virtual favoriți din acest program și îl face să se poarte în consecință, cu abateri intenționate: unii întârzie, unii nu mai vin, unii rămân și la setul de noapte. Juriul vede prognoza făcută dinainte, apoi sosirile care o confirmă sau o corectează, pe aceeași hartă.

## Ce măsurăm

Șase indicatori acoperă tot ce ai cerut. Fiecare se calculează din aceleași evenimente brute trimise de telefon: intrări și ieșiri din zone, plus puncte de locație rare.

| Indicator | Cum se obține | La ce folosește |
| --- | --- | --- |
| Sosiri estimate (ETA și volum) | Telefonul anunță când trece prin inele de distanță în jurul locației. Serverul estimează ora sosirii și adună oamenii pe intervale de 15 minute. | Suplimentarea personalului la porți și parcări înainte de val |
| Ocupare live | Intrări minus ieșiri din perimetru, pe eveniment și pe zonă | Câți oameni sunt înăuntru la ora X |
| Plecări și retenție | Ieșiri din perimetru, raportate la programul artiștilor | Cât personal rămâne noaptea; care artiști țin publicul mai mult |
| Timp petrecut | Durata dintre intrare și ieșire: total, pe zonă, pe atracție | Statistici pentru vizitator; valoarea zonelor pentru organizator |
| Promenadă vs. bilet | Contul are sau nu un bilet înregistrat pentru evenimentul zilei | Două publicuri urmărite separat în toate graficele |
| Prognoză pe artist | Preferințele declarate la înregistrarea biletului, corectate cu prezența reală de la evenimentele trecute | Estimarea audienței la ora la care urcă artistul pe scenă |

### De la eșantion la cifre reale

Biletele scanate dau numărul real de intrări, iar aplicația vede doar o parte din oameni. Raportul dintre cele două este factorul de scalare: dacă au intrat 1.000 de bilete și aplicația vede 200 de telefoane înăuntru, fiecare telefon reprezintă 5 oameni.

Pe promenadă nu există scanare de bilete. Acolo reperul vine de la senzorii de la intrări: ei numără trecerile reale, iar aplicația arată cum se împart oamenii pe zone. Unde nu există nici senzor, panoul arată doar un indice relativ.

## Arhitectură și stack tehnic

Trei surse scriu date: telefoanele reale, telefoanele virtuale și senzorii de la intrări. Un singur API le primește, un proces le agregă, iar panourile și Claude citesc aceleași valori agregate.

&#91;embedded content: arhitectură · 3 surse, un API, 3 interfețe, 3 componente de date\]

Simulatorul intră prin aceeași ingestie ca telefoanele reale, iar senzorii printr-o ingestie separată. Panourile și serverul MCP citesc aceleași agregate, deci arată aceleași cifre.

### Stack tehnic

| Componentă | Tehnologii | De ce |
| --- | --- | --- |
| Aplicație iOS | Swift, SwiftUI, SwiftData, Core Location, MapKit, VisionKit; logica în pachete Swift separate (`LocationCore`, `SyncQueue`, `APIClient`); proiect generat cu XcodeGen sau Tuist | Control complet asupra localizării în fundal; module testabile fără interfață; fără conflicte de merge în proiectul Xcode |
| Simulator de flotă | Un program Swift de linie de comandă care rulează pe Linux, în Docker, și folosește același `LocationCore` ca aplicația | Telefoanele virtuale execută exact logica de pe iPhone, nu o copie rescrisă |
| Contracte | OpenAPI pentru API, JSON Schema pentru evenimentele de locație și pentru citirile senzorilor; clienți generați cu `swift-openapi-generator` și `openapi-typescript` | O singură sursă de adevăr între iOS, simulator, backend și web |
| Backend | Python, FastAPI, SQLAlchemy cu Alembic, pytest; SDK-ul oficial MCP pentru Python | Rapid de scris și de testat; specificația OpenAPI se exportă din cod și se compară în CI cu cea din `contracts/` |
| Date | PostgreSQL cu PostGIS; Redis | Interogări geografice direct în baza de date; stare live rapidă |
| Procesare | Un worker Python cu joburi periodice | Suficient pentru demo; se înlocuiește cu o coadă de mesaje la volum mare |
| Panouri web | Next.js cu TypeScript, Tailwind CSS, shadcn/ui și componente Watermelon UI, MapLibre GL pentru hartă, Playwright pentru teste | Un singur proiect pentru partea de staff și cea de admin |
| Senzori | Un mic serviciu-punte care traduce ce trimite senzorul într-un format comun | Tipul senzorului se poate schimba fără să atingem restul sistemului |
| Infrastructură | Docker Compose pe Mac mini M4 cu Omarchy Linux, imagini arm64, tunel HTTPS public (de exemplu Cloudflare Tunnel), GitHub Actions | Totul pornește cu o comandă; telefoanele și Claude ajung la server de oriunde |
| Build iOS | Xcode pe un Mac cu macOS; runner macOS găzduit pentru CI; instalare directă sau TestFlight | Xcode nu rulează pe Linux, deci Mac mini-ul cu Omarchy nu poate compila aplicația |
| Fișiere și monitorizare | Stocare compatibilă S3 pentru galerii; Sentry și loguri structurate | Imaginile nu stau în baza de date; erorile se văd imediat |

Structura repo-ului: `ios/`, `backend/`, `web/`, `contracts/`, `simulator/`, `infra/`. Versiunile exacte se fixează în faza 0, la ultimele stabile din acel moment.

### Găzduire și porturi

Nu trebuie deschis niciun port de intrare pe router. Tunelul Cloudflare face doar conexiuni de ieșire de pe Mac mini, pe portul 7844 ([documentația Cloudflare](https://developers.cloudflare.com/tunnel/configuration)), iar serviciile ascultă doar local.

| Serviciu | Port local | Expus public |
| --- | --- | --- |
| Panouri web (Next.js) | 3000 | Da, prin tunel, la `festflow.andreinita.com` |
| API, ingestie și MCP (FastAPI) | 8000 | Da, prin tunel, la `api.andreinita.com`, cu MCP la `api.andreinita.com/mcp` |
| PostgreSQL cu PostGIS | 5432 | Nu |
| Redis | 6379 | Nu |
| Stocare imagini | 9000 | Nu; imaginile se servesc prin API |
| Simulator | Niciunul | Nu; vorbește cu API-ul în rețeaua Docker |
| Punte senzori | Niciunul de intrare | Nu; trimite citirile la `api.andreinita.com` |
| SSH | 4444 | Rămâne cum este azi |

Ce e nevoie de la tine când începe implementarea:

- [ ] Domeniul `andreinita.com` adăugat în contul tău Cloudflare, cu DNS-ul administrat acolo
- [ ] Un tunel cu două rute: `festflow.andreinita.com` spre portul 3000 și `api.andreinita.com` spre portul 8000
- [ ] Tokenul tunelului pus pe Mac mini ca secret, nu în repo
- [ ] Docker și Docker Compose pe Mac mini, cu ieșire permisă pe porturile 443 și 7844
- [ ] O cheie SSH dedicată pentru deploy

## Aplicația iOS pentru festivalieri

Aplicația are șapte ecrane principale și trebuie să fie utilă vizitatorului chiar dacă refuză localizarea. Altfel nu trece de App Review și nici nu o instalează nimeni.

| Ecran | Ce face | Note tehnice |
| --- | --- | --- |
| Cont și onboarding | Creare cont, apoi explicația localizării cu beneficiul pentru vizitator | Sign in with Apple și e-mail. Permisiunea se cere în doi pași: „În timpul utilizării”, apoi „Întotdeauna”. |
| Înregistrare bilet | Scanează codul QR și leagă biletul de cont și de eveniment | VisionKit `DataScannerViewController`. Codul e un token semnat, verificat pe server. |
| Preferințe | După scanare, arată line-up-ul acelui eveniment: alege și ordonează artiștii favoriți, bifează atracțiile de interes | Întrebările se generează din datele evenimentului, nu sunt scrise în cod. |
| Acasă | Evenimentul de azi, programul, harta cu zonele | MapKit, cu poligoanele zonelor desenate peste hartă |
| Atracții | Listă cu mini-galerie și descriere scurtă; la apăsare, pagina de detaliu cu program, locație și „mă interesează” | Imaginile vin din backend și se păstrează în cache pentru offline. |
| Statisticile mele | Timp total în Nibiru, timp pe zone (bar, stand, scenă), pe zile | Calculate local din coada de evenimente, apoi confirmate de server |
| Setări și confidențialitate | Pauză la localizare, export și ștergere date, retragerea acordului | Trebuie să fie la fel de ușor de oprit ca de pornit. |

Un vizitator fără bilet își face cont la fel și este marcat „promenadă”. Dacă scanează un bilet mai târziu, trece în categoria „cu bilet” doar pentru zilele acelui eveniment.

Date locale: SwiftData pentru bilete, conținut și coada de evenimente. Arhitectură: un modul separat `LocationEngine`, fără dependențe de interfață, ca să poată fi testat cu trasee GPX în simulator.

## Motorul de localizare și sincronizarea offline

Motorul funcționează în trei trepte, ca să consume baterie doar când datele contează. Aceasta e partea cea mai riscantă a proiectului și merită construită și testată pe teren devreme.

| Treaptă | Când e activă | Ce folosește | Ce trimite |
| --- | --- | --- | --- |
| Departe | Doar cu bilet activ, în ziua evenimentului, la zeci de km de locație | Serviciul de schimbări semnificative de locație (consum foarte mic) | Trecerea prin praguri de distanță, de exemplu 50, 15 și 3 km |
| Aproape | Sub 3 km de locație | Geofence pe perimetru și pe porți (`CLMonitor`) | Intrarea și ieșirea din perimetru |
| În incintă | Înăuntrul perimetrului | Actualizări continue (`CLLocationUpdate.liveUpdates` cu `CLBackgroundActivitySession`), rărite când telefonul stă pe loc | Intrări și ieșiri din zone, plus un punct de locație la 1–2 minute |

### Zonele

iOS permite cel mult 20 de regiuni monitorizate per aplicație, iar Nibiru are mai multe zone decât atât. De aceea sistemul monitorizează doar perimetrul, iar în incintă aplicația verifică singură în ce poligon cade fiecare punct. Poligoanele se descarcă din backend ca GeoJSON, deci zonele se schimbă din panoul de admin fără actualizarea aplicației.

Reguli care compensează imprecizia GPS-ului în mulțime:

- o vizită se înregistrează doar după 2 minute continue în zonă;
- ieșirea se confirmă după două puncte consecutive în afara zonei;
- punctele cu precizie raportată mai slabă de 50 m se ignoră.

### ETA

La fiecare prag de distanță, aplicația cere timpul de drum până la locație (`MKDirections.calculateETA`) și îl trimite serverului. Fără internet, serverul estimează ulterior din distanță și din viteza medie observată. Urmărirea de la distanță se aplică doar celor cu bilet activ, în ziua evenimentului și cu câteva ore înainte de deschidere. Un vizitator fără bilet este urmărit doar cât se află în perimetrul Nibiru; în afara lui, aplicația nu colectează nimic.

### Coada offline

Fiecare eveniment primește un UUID și ora telefonului, apoi se scrie întâi local. Trimiterea se face în loturi printr-un `URLSession` de fundal, când `NWPathMonitor` vede rețea. Serverul ignoră duplicatele după UUID, iar telefonul șterge un eveniment doar după confirmare. Astfel o rețea căzută întârzie datele, dar nu le pierde.

Consecința pentru panouri: „live” înseamnă „ce a ajuns până acum”. Panoul de staff arată cât de proaspete sunt datele, iar rapoartele finale se recalculează după ce sosesc și loturile întârziate.

## Backend

Pentru demo ajunge un singur serviciu API cu o bază de date PostgreSQL și un proces de agregare, pornite cu Docker Compose pe un singur server. Propunere de stack, deschisă la schimbări: FastAPI, PostgreSQL cu PostGIS, Redis pentru starea live și un singur proiect web (React sau Next.js) pentru ambele panouri.

### Model de date

| Tabel | Ce ține |
| --- | --- |
| `users` | Cont, acorduri date cu dată și versiune, identificator pseudonim pentru analiză |
| `devices` | Telefon real sau virtual; cele virtuale sunt marcate, ca să poată fi filtrate |
| `events` | Festival sau zi de promenadă: interval, locație, perimetru |
| `tickets` | Cod semnat, eveniment, stare (emis, înregistrat în cont, scanat la poartă), ora scanării |
| `artists`, `performances` | Line-up: artist, scenă, oră de început și de sfârșit |
| `zones` | Poligon, tip (perimetru, poartă, scenă, bar, stand, atracție), capacitate, eveniment opțional |
| `attractions` | Titlu, descriere, galerie, program, zona de care aparține |
| `preferences` | Artiștii favoriți în ordine și atracțiile bifate, per utilizator și eveniment |
| `location_events` | Evenimentele brute de la telefon, doar adăugate, cu UUID unic |
| `sensors` | Senzor, poarta la care stă, tip, real sau virtual |
| `sensor_readings` | Treceri numărate pe interval, pe direcție dacă senzorul o distinge |
| `visits` | Derivat: utilizator, zonă, intrare, ieșire, durată |
| `aggregates` | Derivat, pe intervale de 5 minute: ocupare pe zonă, sosiri estimate, plecări, numărători de senzor, pe tip de public |

### Grupuri de endpoint-uri

- Autentificare și cont, inclusiv export și ștergere date
- Bilete: înregistrare în cont, scanare la poartă
- Conținut: evenimente, line-up, zone (GeoJSON), atracții
- Preferințe
- Ingestie: primire de loturi de evenimente, idempotentă
- Statisticile vizitatorului
- Flux live pentru panoul de staff (Server-Sent Events sau WebSocket)
- Administrare și rapoarte, cu export CSV

### Procesare

1. Ingestia validează lotul și îl scrie în `location_events`.
2. Un proces transformă intrările și ieșirile în `visits`. O vizită fără ieșire se închide automat dacă telefonul tace mai mult de un prag configurabil.
3. La fiecare minut se recalculează `aggregates` și factorul de scalare din biletele scanate.
4. Panoul de staff primește noile valori prin fluxul live.

Prognoza pe artist și pe ore de vârf este descrisă în secțiunea „Prognoza orelor de vârf”: pornește din preferințele declarate la înregistrarea biletului și se corectează live cu ETA-ul fiecărui telefon. Un model învățat are sens abia când există date din mai multe evenimente.

La scară de festival mare s-ar schimba două lucruri: o coadă de mesaje între ingestie și procesare și o bază de date pentru serii de timp pentru evenimentele brute.

## Panoul de staff

Panoul de staff răspunde la o singură întrebare: unde am nevoie de oameni în următoarea oră. Este o pagină web gândită întâi pentru telefon și tabletă și arată doar cifre agregate, niciodată persoane.

- **Ocupare acum:** total în incintă și pe fiecare zonă, pe hartă, colorat după gradul de încărcare față de capacitate. Separat pentru public cu bilet și promenadă.
- **Sosiri estimate:** câți oameni ajung în următoarele 15, 30 și 60 de minute.
- **Plecări:** câți au ieșit în ultima oră și câți au rămas, pe curba nopții.
- **Program:** artiștii care urmează, cu audiența prognozată lângă fiecare.
- **Personal recomandat:** număr de oameni per zonă, calculat dintr-un raport vizitatori per angajat stabilit de admin.
- **Alerte:** zonă peste prag, val de sosiri mai mare decât cel planificat, date mai vechi de câteva minute.
- **Scanare la poartă:** în demo, staff-ul scanează biletele cu camera din browser. Aceste scanări sunt numărătoarea reală față de care se calibrează totul.

În demo nu există roluri: un singur cont vede toate zonele. Numărătorile de la senzorii de la intrări apar lângă estimările din aplicație, ca cele două surse să poată fi comparate direct.

## Panoul de admin

Panoul de admin configurează tot ce văd celelalte două aplicații și produce rapoartele de după eveniment. Nimic din conținut nu este scris în codul aplicației.

| Modul | Ce se poate face |
| --- | --- |
| Evenimente și line-up | Creare festival sau zi de promenadă, artiști, scene, ore |
| Editor de zone | Desenarea poligoanelor pe hartă, tip și capacitate pentru fiecare, praguri de distanță pentru ETA |
| Atracții | Titlu, descriere, galerie foto, program, legarea de o zonă |
| Bilete | Generare de coduri QR pentru demo; import dintr-un sistem extern prin adaptor |
| Praguri și personal | Raportul vizitatori per angajat și pragurile de alertă |
| Rapoarte | Curba de ocupare, retenția după fiecare artist, timp petrecut pe zonă, promenadă vs. bilet, prognoză față de realitate, export CSV |
| Simulator | Pornește și controlează telefoanele și senzorii virtuali: scenariu, viteză de derulare, mutarea unui telefon cu mouse-ul pe hartă |

Simulatorul este obligatoriu pentru pitch. Fără mii de telefoane reale, panourile ar fi goale. Demo-ul bun combină o seară simulată, derulată accelerat, cu 2–3 telefoane reale care se văd mișcându-se pe aceeași hartă.

## Design

Panoul web se construiește din componente gata făcute, pe Tailwind CSS și shadcn/ui, cu piese din [Watermelon UI](https://ui.watermelon.sh/) pentru schelet și animații. Aplicația de iPhone rămâne SwiftUI nativ și preia aceleași culori și aceeași tipografie, pentru că Watermelon UI este o bibliotecă React și nu se poate folosi în Swift.

### Direcția vizuală

Panoul arată ca o cameră de control folosită noaptea: fundal închis, hartă estompată, iar culoarea apare doar unde poartă o informație.

| Element | Alegere | De ce |
| --- | --- | --- |
| Temă | Întunecată implicit: fundal `#0B0D10`, suprafețe `#14171C`, text `#E8EAED` | Se citește ușor noaptea și pe un proiector, iar harta și cifrele ies în față |
| Cu bilet | Violet `#8B7CF6` | O singură culoare, aceeași pe hartă, în grafice și în aplicație |
| Promenadă | Turcoaz `#2DD4BF` | Se distinge clar de violet, inclusiv pentru cei cu deficiențe de vedere a culorilor |
| Încărcarea zonelor | Verde, galben, roșu, folosite doar pentru capacitate | Dacă roșul apare, înseamnă mereu același lucru |
| Cifre | Font monospațiat cu cifre de lățime egală | Contoarele nu „dansează” când se schimbă valorile |
| Mișcare | Punctele alunecă între poziții, contoarele se derulează, datele live pulsează discret | Mișcarea arată că sistemul e viu; nimic decorativ |

Culorile sunt o propunere de pornire și se pot schimba dintr-un singur fișier de variabile.

### Pagina panoului

1. **Bara de sus:** patru cifre mari (în incintă, sosesc în 30 de minute, pleacă pe oră, prospețimea datelor), ora simulată, viteza de derulare și eticheta „date simulate”.
2. **Stânga, două treimi din ecran:** harta, cu zonele colorate după încărcare și telefoanele ca puncte, violet sau turcoaz.
3. **Dreapta:** graficul cu cele trei curbe ale serii, apoi cardurile pe artist, cu artistul care urmează primul.
4. **Jos:** tabelul zonelor: oameni acum, timp mediu petrecut, tendință, numărătoarea senzorului.

Un clic pe o zonă sau pe un artist filtrează toată pagina. Marioneta se activează dintr-un buton de pe hartă.

### De unde vine fiecare piesă

| Piesă | Sursă |
| --- | --- |
| Scheletul paginii, bara laterală, cardurile de cifre | Un șablon de dashboard din Watermelon UI |
| Contoare animate, tranziții, stări de încărcare | Componentele animate din Watermelon UI |
| Butoane, tabele, dialoguri, meniuri | shadcn/ui |
| Grafice | Componenta de grafice din shadcn/ui |
| Hartă | MapLibre GL, cu un stil întunecat propriu |
| Ecranele de iPhone | SwiftUI, Swift Charts și MapKit, cu aceleași culori |

Componentele exacte se aleg la instalare, din catalogul lor. Înainte de a copia cod, verifică licența din repo-ul Watermelon UI: pagina lor spune „gratuit și open source”, dar nu numește licența.

### Cum rămâne designul consecvent când lucrează agenții

- Culorile, razele și spațierile stau într-un singur fișier de variabile; niciun agent nu scrie o culoare direct într-o componentă.
- Componentele de bază se instalează o singură dată, în faza de bază; taskurile ulterioare doar le compun.
- Fiecare PR de interfață atașează o captură de ecran, iar verificatorul o compară cu macheta.

## Senzori de prezență la intrări

Senzorii intră în sistem pe o cale proprie, direct în backend, și apar în panoul de staff ca numărătoare reală la porți. Aplicația de iPhone nu se schimbă deloc și nu depinde de ei.

1. Senzorul trimite ce știe el (un impuls, un contor, un mesaj) către un mic serviciu-punte.
2. Puntea traduce în formatul comun: senzor, moment, număr de treceri și direcție, dacă senzorul o distinge.
3. Backend-ul primește citirile la un endpoint separat de cel al telefoanelor și le scrie în `sensor_readings`.
4. Agregarea le adună pe aceleași intervale de 5 minute ca restul datelor.
5. Panoul de staff și serverul MCP le arată lângă estimările venite din aplicație.

| Ce aduc senzorii | Efect |
| --- | --- |
| Numărătoare reală la intrări | Îi prinde și pe cei fără aplicație sau fără localizare pornită |
| Factor de scalare pe promenadă | Rezolvă lipsa scanării de bilete: știm câți au intrat, iar aplicația arată cum se împart pe zone |
| Verificare încrucișată | Dacă aplicația și senzorul diverg mult, panoul ridică o alertă de calitate a datelor |
| Măsurarea predicțiilor | Sosirile estimate din ETA se compară cu trecerile reale de la poartă |

### Limite de știut

- **Direcția.** Un senzor de prezență simplu numără treceri, nu spune dacă omul intră sau iese. Pentru ocupare e nevoie fie de culoare separate de intrare și ieșire, fie de doi senzori în serie, la care ordinea declanșării dă direcția.
- **Grupurile.** Doi oameni lipiți pot fi numărați ca unul. Eroarea se măsoară numărând manual câteva minute și se corectează cu un coeficient per senzor.
- **Căderile.** Un senzor care tace apare în panou ca „fără date”, nu ca zero treceri.

### La demo

Senzorul real stă la o intrare și numără live. Celelalte porți primesc senzori virtuali, generați de simulator în același format și marcați ca atare. Astfel panoul arată complet, iar partea reală se vede când cineva trece prin fața senzorului.

## Simulare și harta demo

Demo-ul folosește trei feluri de „telefoane”, de la multe și virtuale la puține și reale, toate vizibile pe aceeași hartă demo. Cheia este ca telefoanele virtuale să ruleze același cod de localizare ca iPhone-ul.

### Același cod pe iPhone și în simulator

Logica de localizare se împarte în două pachete:

- `LocationCore` este Swift pur: în ce zonă cade un punct, regulile de confirmare, vizitele, coada offline. Nu știe nimic despre iOS.
- `LocationEngine` este stratul subțire de iOS care ia punctele din Core Location și le dă nucleului.

Swift rulează și pe Linux, deci simulatorul de flotă pornește mii de instanțe `LocationCore` în Docker, pe Mac mini, fiecare alimentată cu un traseu în loc de GPS. Ce apare în panou pentru un telefon virtual este exact ce ar produce un iPhone pe același traseu.

### Cele trei feluri de telefoane

| Fel | Ce este | Câte | Ce demonstrează |
| --- | --- | --- | --- |
| Flotă virtuală | Telefoane virtuale conduse de un scenariu: sosesc, își aleg destinațiile după preferințe, stau, pleacă | Sute sau mii | Volumul: ocupare, sosiri, plecări, prognoze |
| Telefon „marionetă” | Un telefon virtual pe care îl tragi cu mouse-ul pe hartă, direct în panou | 1–3 | Cauză și efect, pe loc: îl muți de la bar la scenă, cronometrul unei zone se oprește și pornește al celeilalte |
| iPhone real cu locație simulată | Aplicația adevărată, pe un iPhone ținut în mână, cu un traseu GPX redat din Xcode | 1–2 | Că aplicația reală face același lucru: statisticile personale se schimbă pe ecranul telefonului |

Pentru al treilea fel, iPhone-ul trebuie pornit din Xcode, de pe un Mac cu macOS; Xcode îi dă telefonului coordonatele din fișierul GPX în locul GPS-ului.

### Harta

Fără planul oficial, demo-ul folosește o hartă proprie, construită după același model ca Nibiru: o promenadă cu acces liber, locații cu bilet lipite de ea și atracții de o parte și de alta. Nu pretinde că e harta lor, dar dovedește exact cazul lor.

&#91;embedded content: harta demo · 9 zone, 3 senzori, la scară\]

Cum e gândită:

- **La scară.** Complexul are cam 650 pe 300 m. Cea mai mică zonă are aproape 100 m lățime, iar promenada 44 m, deci toate sunt peste pragul de 30–40 m cerut de GPS.
- **Două publicuri.** Arena și Sala de comedie cer bilet; restul e acces liber. Un telefon fără bilet care intră în Arena e un caz de test, nu o eroare.
- **Trei senzori.** Câte unul la cele două intrări de pe promenadă și unul la poarta Arenei. La demo, unul dintre ei este cel real.
- **Perimetrul.** Linia întreruptă este geofence-ul: în afara ei, un vizitator fără bilet nu este urmărit deloc.
- **Aleile.** Promenada este axa; fiecare zonă se leagă de ea printr-o alee scurtă. Telefoanele virtuale merg doar pe alei, cu viteză de pieton și cu o eroare GPS adăugată de 5–15 m.

Harta este definită în metri, față de un punct de ancorare, și se exportă ca GeoJSON pentru aplicație, simulator și panouri. Ancora se poate muta: pe coasta de lângă Costinești, ca să arate ca locul real, sau peste un spațiu deschis de lângă hackathon, ca cele două iPhone-uri să poată fi plimbate efectiv prin zone.

### Scenariul unei seri

Un fișier de scenariu descrie seara: câți vizitatori, câți cu bilet și câți doar pe promenadă, curba sosirilor, programul artiștilor și preferințele fiecărui vizitator virtual. Simulatorul o derulează accelerat, de exemplu o seară întreagă în 10 minute.

Fiecare vizitator virtual decide singur unde merge: la scenă când cântă un artist favorit, la bar între concerte, spre ieșire după ultimul favorit. Așa prognoza pe artist poate fi comparată în demo cu „realitatea” simulată.

În scenariu se pot injecta incidente: rețeaua cade trei minute, un artist întârzie, o poartă se închide. Același scenariu fix este și testul de aur din CI.

### Desfășurarea demo-ului

1. Pornește seara simulată. Panoul arată valul de sosiri din ETA înainte ca telefoanele să ajungă la porți.
2. La intrare, senzorul real numără când trece cineva prin fața lui; senzorii virtuali acoperă restul porților.
3. Muți un telefon marionetă dintr-o zonă în alta și timpul petrecut se schimbă pe loc.
4. Cele două iPhone-uri reale parcurg trasee GPX diferite, unul cu bilet și unul doar pe promenadă, și își arată statisticile pe ecran.
5. Tai rețeaua telefoanelor virtuale. Când revine, panoul se completează retroactiv din cozile offline.
6. Întrebi Claude, prin MCP, câți oameni sunt la Scena centrală și cât stau în medie. Răspunsul are aceeași cifră ca panoul.

Panourile marchează vizibil datele ca simulate, ca nimeni din echipa Nibiru să nu le ia drept cifre reale ale complexului. Ca rezervă, tot sistemul poate rula local pe un laptop, fără tunel, dacă internetul de la hackathon cade.

## Confidențialitate, GDPR și App Store

Urmărirea locației este partea care poate bloca proiectul, atât legal, cât și la Apple, așa că regulile de mai jos intră în arhitectură de la început. Nu sunt consultanță juridică; înainte de un pilot real e nevoie de un jurist sau un DPO.

### GDPR

- **Acord explicit și separat.** Localizarea este opțională, cerută distinct de crearea contului, și poate fi retrasă oricând. Accesul la eveniment nu poate depinde de ea.
- **Minimizare.** Urmărire doar în zilele de eveniment și doar în jurul locației, nu toată vara. Puncte rare, nu traseu continuu.
- **Pseudonimizare.** Analiza lucrează cu un identificator separat de cont. Panourile arată doar agregate și ascund orice grup mai mic de 10 persoane.
- **Retenție.** Evenimentele brute se șterg după un termen fix, de exemplu 30 de zile; rămân doar agregatele.
- **Evaluare de impact.** Monitorizarea locației la scară mare cere foarte probabil o evaluare de impact (DPIA) înainte de lansare.
- **Minori.** În România, vârsta de la care un minor își poate da singur acordul pentru servicii online este 16 ani ([White & Case](https://www.whitecase.com/insight-our-thinking/gdpr-guide-national-implementation-romania)), iar unele evenimente Nibiru primesc public de la 14 ani ([program](https://zilesinopti.ro/nibiru/embed/)). Pentru demo, cea mai simplă variantă e localizarea doar pentru conturi de 16+. Există și un proiect de lege privind „majoratul online”, votat de Senat în octombrie 2025 ([CMS](https://cms.law/en/rou/legal-updates/romania-approves-draft-law-creating-stricter-rules-for-protecting-children-online)); stadiul lui trebuie verificat.

### App Store

Apple acceptă localizarea doar când este legată direct de funcțiile pe care aplicația le oferă utilizatorului și cere ca textul de permisiune să descrie clar și complet folosirea datelor ([ghid Apple](https://developer.apple.com/help/app-review/guideline-reference/5-1-1-purpose-strings)). O aplicație care urmărește în fundal doar pentru statisticile organizatorului riscă respingerea. Pentru hackathon nu trecem prin App Review: aplicația se instalează din Xcode sau prin TestFlight, deci regula contează abia la o lansare publică.

Ce rezultă pentru produs:

- Localizarea trebuie să aducă ceva vizitatorului: statisticile personale, gradul de aglomerare la baruri și scene, notificări când începe un artist favorit în apropiere.
- Aplicația rămâne complet utilizabilă fără localizare: bilet, program, atracții.
- Textele de permisiune spun explicit și că datele agregate ajută organizatorul la dimensionarea personalului.
- Eticheta de confidențialitate din App Store declară locația precisă ca dată legată de utilizator.
- Notele pentru App Review includ un cont de test, un bilet demo și un traseu GPX care arată funcțiile bazate pe locație.

## Etape de livrare

Acesta este planul complet, pentru finală și după; semifinala folosește varianta redusă de la începutul documentului. Opt faze, fiecare încheiată cu ceva ce se poate arăta. Faza 0 fixează contractele dintre componente; de acolo încolo, iOS, backend, web și simulatorul avansează în paralel în fiecare fază.

| Fază | Ce se construiește | Ce se poate arăta la final |
| --- | --- | --- |
| 0. Fundație | Monorepo, contractele, CI pe schelet, Docker Compose pe Mac mini, tunelul public, harta demo exportată ca GeoJSON | Pipeline verde pe toate componentele, harta demo în browser |
| 1. Conturi și conținut | Autentificare, evenimente, line-up, atracții; CRUD în admin; lista de atracții în aplicație | Adaugi o atracție în admin și apare în aplicație cu galerie |
| 2. Bilete și preferințe | Generare QR, scanare în aplicație, întrebările despre artiști și atracții | Fluxul complet al biletului, de la emitere la preferințe |
| 3. Localizare, offline și simulator | Editorul de zone, `LocationCore`, `LocationEngine`, coada locală, ingestia, simulatorul de flotă, telefonul marionetă | Un telefon virtual tras cu mouse-ul pe harta demo și două iPhone-uri reale pe trasee GPX |
| 4. Date live și MCP de citire | Vizite, agregate, panoul de staff, statisticile vizitatorului, uneltele MCP de citire | Ocuparea pe zone se schimbă live, iar Claude răspunde cu aceleași cifre |
| 5. Predicție | ETA pe praguri de distanță, prognoza pe artist, alerte, personal recomandat | Valul de sosiri apare în panou înainte să ajungă la porți |
| 6. Senzori | Serviciul-punte, ingestia de senzori, senzorii virtuali, senzorul real | Numărătoarea senzorului lângă estimarea din aplicație |
| 7. Repetiția de demo | Scenariul serii, rapoarte, uneltele MCP de acțiune, finisaje, varianta locală de rezervă | Demo-ul complet, cap-coadă, repetat de cel puțin două ori |

Faza 3 conține cel mai mare risc tehnic și este și miezul demo-ului. Dacă timpul până la hackathon e scurt, fazele 5 și 6 se pot reduce: predicția la varianta de bază și senzorii la un singur endpoint cu senzorul real.

## Flux de lucru cu agenți și CI

Fiecare task trece prin aceeași buclă: implementare, verificare independentă, reparare dacă e cazul, verificare din nou, apoi CI și coada de merge. Ramura `main` rămâne verde tot timpul, iar agenții pot lucra în paralel și nesupravegheat fără să se calce.

&#91;embedded content: bucla unui task · 4 pași, o decizie, o buclă de reparare\]

Un CI roșu trimite PR-ul tot la reparare, prin aceeași buclă.

### Rolurile din buclă

| Rol | Ce primește | Ce produce |
| --- | --- | --- |
| Planificator | Faza curentă și contractele | Taskuri mici, fiecare cu criterii de acceptare, lista de teste așteptate și fișierele pe care are voie să le atingă |
| Implementator | Un singur task, într-un worktree și o ramură proprii | Cod plus teste, un PR sub câteva sute de linii |
| Verificator | Doar diff-ul, criteriile de acceptare și rezultatele testelor, fără raționamentul implementatorului | Verdict: trece sau pică, cu o listă concretă de probleme |
| Al doilea verificator | PR-urile care ating localizarea, datele personale, autentificarea sau migrările | Un al doilea verdict independent, în locul aprobării umane |
| Reparator | Raportul verificatorului și logurile CI | Commit-uri de corecție pe același PR |
| Arbitru | Taskurile care au eșuat de trei ori, cu tot istoricul | Replanificare: sparge taskul, schimbă abordarea sau îl trece ca blocat în raportul zilnic |

Verificatorul este un agent separat, cu context curat, ca lucrarea să nu se noteze singură. Niciun PR nu așteaptă un om: după trei runde de reparare eșuate, taskul trece la arbitru. Agenții nu țin secrete și nu fac deploy direct; pe Mac mini ajunge doar ce a trecut prin coada de merge.

Planificatorul, arbitrul și al doilea verificator rulează pe Fable. Implementatorii și verificatorii de rutină rulează pe Opus 5.5, cu excepția taskurilor marcate complexe; regula și lista sunt în secțiunea „Taskuri și modele”.

### De ce nu se strică în paralel

- **Contract întâi.** Specificația OpenAPI și schema evenimentelor de locație stau în `contracts/`. Clienții Swift și TypeScript se generează din ele. O schimbare de contract este un PR separat, unul singur deschis la un moment dat.
- **Proprietate pe directoare.** Un task atinge un singur domeniu: `ios/`, `backend/` sau `web/`. Două taskuri paralele nu au voie să declare aceleași fișiere.
- **Resurse seriale.** Migrările de bază de date se fac pe rând; CI respinge două capete de migrare. Proiectul Xcode se generează dintr-un fișier de configurare, ca să nu apară conflicte în `.xcodeproj`.
- **Coadă de merge.** Fiecare PR este retestat peste starea curentă a lui `main` înainte de a intra. Două PR-uri verzi separat, dar incompatibile împreună, nu ajung amândouă în `main`.
- **Funcții ascunse.** Ce nu e gata stă în spatele unui feature flag, deci se poate integra zilnic fără să strice demo-ul.

### Pipeline-uri CI

| Pipeline | Rulează la | Ce verifică |
| --- | --- | --- |
| Contracte | Orice PR | Clienții generați sunt la zi; schimbările incompatibile în API sunt semnalate |
| Backend | PR-uri în `backend/` | Lint, tipuri, teste cu o bază PostgreSQL + PostGIS reală, migrările aplicate de la zero |
| Web | PR-uri în `web/` | Tipuri, lint, teste de componente, teste de browser pe fluxurile de staff și admin |
| iOS | PR-uri în `ios/` | Build, teste unitare, redarea traseelor GPX prin `LocationEngine`, pe runner macOS |
| Cap-coadă | La intrarea în coada de merge și noaptea | Pornește tot sistemul, rulează simulatorul cu un scenariu fix și compară agregatele cu valorile cunoscute |
| Securitate | Orice PR | Secrete scurse în cod, dependențe vulnerabile, commit-uri sau texte care atribuie munca unui agent AI |

Două seturi de teste „de aur” păzesc logica pe care agenții o pot strica fără să se vadă: trasee GPX înregistrate pe teren, cu vizitele așteptate pentru fiecare, și un eveniment simulat cu ocuparea și timpii petrecuți cunoscuți dinainte.

### Lucrul asincron

1. Taskurile stau într-o listă cu dependențe. Un agent preia doar un task ale cărui dependențe sunt deja în `main`.
2. Fiecare agent lucrează în worktree-ul lui și își lasă starea în PR: ce a făcut, ce a testat, ce a rămas.
3. Bucla implementare–verificare–reparare rulează singură până la verde sau până la limita de trei runde, când intervine arbitrul.
4. Toate PR-urile verzi intră singure în coada de merge. Cele din zonele sensibile au nevoie de două verdicte independente.
5. Noaptea, pipeline-ul cap-coadă rulează pe `main`. O regresie anulează automat commit-ul vinovat și deschide un task nou, cu logurile atașate.
6. Dimineața există un raport: ce a intrat, ce a fost anulat, ce e blocat. Îl citești când vrei; nimic nu te așteaptă.

Ce nu pot verifica agenții este GPS-ul real. Simulatorul acoperă logica, dar o plimbare cu telefonul prin câteva zone desenate rămâne singura dovadă că merge și pe teren. Traseul înregistrat intră apoi în setul de teste GPX.

### Regulă: agenții AI nu apar ca contribuitori

Contribuitorii acestui repository sunt doar oamenii. Licența (`LICENSE`) dă drepturi doar contribuitorilor umani din istoria ramurii `main`, deci orice agent AI care lucrează aici respectă regulile de mai jos, fără excepție:

- Autorul și cel care face commit-ul (`author` și `committer`) este omul care a pornit agentul, cu numele și emailul lui din Git. Agentul nu folosește o identitate proprie.
- Mesajele de commit nu conțin trailere `Co-Authored-By`, `Signed-off-by` sau altele care numesc un agent, un model ori o adresă de tip `noreply@anthropic.com`.
- Descrierile de PR, comentariile, codul și documentația nu conțin semnături de tipul „Generated with …”, „Co-authored by …” sau alt text care atribuie munca unui agent AI.
- Agentul nu se adaugă în fișiere de autori, de contribuitori sau de atribuire (`AUTHORS`, `CONTRIBUTORS`, `CITATION.cff`, `package.json` și altele).
- Această regulă are prioritate față de setările implicite ale oricărui agent sau instrument care adaugă automat astfel de atribuiri.

Pipeline-ul de securitate respinge orice PR care încalcă regula.

## Suport MCP

Serverul MCP este pentru client: echipa Nibiru își conectează propriul Claude și întreabă în limbaj natural tot ce se vede în panouri. Regula de proiectare este paritatea: orice cifră din interfață are o unealtă MCP care o returnează.

| Unde | Ce înseamnă | Prioritate |
| --- | --- | --- |
| Serverul MCP al platformei | Cineva din echipa Nibiru întreabă din Claude: „câți oameni mai sunt la Scena centrală și câți pleacă de obicei după artistul ăsta?” | Mare: e funcția care se vede în demo |
| MCP pentru agenții de dezvoltare | Agenții din bucla de implementare pornesc simulatorul și citesc agregatele prin aceleași unelte MCP | Mare: face verificarea automată mai solidă |
| Surse externe (vreme, trafic, vânzări) | Nu avem acces la datele lor, deci rămân în afara demo-ului | Fără |

### Unelte de citire

| Unealtă | La ce răspunde |
| --- | --- |
| `get_live_occupancy` | Câți oameni sunt acum în incintă sau într-o zonă, pe tip de public |
| `get_visitor_split` | Câți sunt cu bilet și câți doar pe promenadă, acum sau pe un interval |
| `get_arrival_forecast` | Câți ajung în următoarele 15, 30, 60 de minute |
| `get_departure_curve` | Cum s-a golit incinta într-o noapte și câți au rămas după fiecare artist |
| `get_dwell_stats` | Cât se stă într-o zonă sau la o atracție, pe interval |
| `get_zone_engagement` | Cât de căutată e o zonă: vizite, timp mediu, câți trec pe lângă și câți se opresc |
| `get_zone_flows` | De unde vin oamenii într-o zonă și unde merg după |
| `get_gate_counts` | Trecerile numărate de senzori la fiecare intrare, lângă estimarea din aplicație |
| `get_artist_forecast` | Audiența estimată la un concert și orele de vârf ale serii, din preferințe și ETA |
| `get_staffing_recommendation` | Câți oameni de personal sunt necesari pe zonă și oră |
| `compare_events` | Două evenimente sau două seri, pe același indicator |
| `get_data_quality` | Cât de proaspete sunt datele, mărimea eșantionului, factorul de scalare, dacă datele sunt simulate |
| `list_alerts` | Alertele active și istoricul lor |
| `list_attractions`, `get_schedule` | Conținutul din admin: atracții, program, zone |
| `query_metrics` | Interogare liberă, dar restrânsă la indicatori și dimensiuni predefinite, fără SQL brut |

### Unelte de acțiune

Toate cer confirmarea unui om înainte de execuție.

| Unealtă | Ce face |
| --- | --- |
| `send_staff_alert` | Trimite un mesaj echipei unei zone |
| `update_threshold` | Schimbă un prag de alertă sau raportul vizitatori per angajat |
| `run_simulation` | Pornește un scenariu în simulator, de exemplu „ce se întâmplă dacă mutăm artistul la 23:00” |
| `export_report` | Generează raportul unui eveniment |
| `draft_content` | Pregătește o atracție sau o modificare de program ca ciornă, publicată doar de admin |
| `notify_visitors` | Notificare către vizitatorii dintr-o zonă, de exemplu „barul de lângă scenă e liber”; cea mai sensibilă, deci ultima implementată |

### Resurse și prompturi

- **Resurse:** programul evenimentului, harta zonelor, glosarul indicatorilor. Glosarul contează: fără el, un model poate confunda „utilizatori văzuți” cu „oameni estimați”.
- **Prompturi predefinite:** briefing de început de tură, rezumatul nopții, raport post-eveniment, analiza unui interval orar.

### Reguli de siguranță

- Serverul MCP nu are nicio unealtă care să returneze date despre o persoană. Expune doar agregate, cu același prag minim de 10 persoane ca panourile.
- Autentificare OAuth. În demo există un singur nivel de acces, care vede tot ce văd panourile.
- Fiecare apel de unealtă intră într-un jurnal de audit, cu utilizatorul și parametrii.
- Textele introduse de oameni (descrieri, mesaje) ajung la model marcate ca date, ca să nu poată fi folosite pentru injecție de instrucțiuni.
- Paritatea se verifică automat: un test din CI parcurge cardurile și graficele din panouri și pică dacă vreunul nu are o unealtă MCP corespondentă.

### Implementare

Serverul MCP stă în același backend FastAPI, la `/mcp`, scris cu SDK-ul oficial Python, peste transportul Streamable HTTP. Uneltele sunt învelișuri subțiri peste același strat de servicii ca endpoint-urile REST, deci nu există logică dublată.

Revizia curentă a specificației, 2026-07-28, are un nucleu fără stare ([anunțul oficial](https://blog.modelcontextprotocol.io/posts/2026-07-28/)). Asta se potrivește cu arhitectura noastră: orice instanță de backend poate răspunde oricărui apel. Vechiul transport HTTP+SSE este marcat ca depreciat ([changelog](https://modelcontextprotocol.io/specification/latest/changelog)), deci nu îl implementăm.

În CI apare un pipeline nou: schemele uneltelor se compară cu un instantaneu salvat, iar fiecare unealtă este apelată pe evenimentul simulat de aur și răspunsul se verifică față de valorile cunoscute. Uneltele de citire vin odată cu faza 4, cele de acțiune în faza 6.

Ca echipa Nibiru să-l poată adăuga în Claude, serverul trebuie să fie public pe HTTPS. În demo trece prin același tunel ca restul API-ului.

## Statistici și predicții pentru viitor

Din aceleași evenimente brute se pot scoate mult mai multe decât cei șase indicatori de bază. Statisticile descriptive sunt posibile după un singur eveniment; predicțiile utile cer cel puțin un sezon de date reale.

### Statistici noi

| Statistică | La ce răspunde | Posibilă după |
| --- | --- | --- |
| Fluxuri între zone | De unde vin oamenii la barul X și unde pleacă după | Un eveniment |
| Reținere pe artist | Ce parte din public rămâne după fiecare concert | Un eveniment |
| Punctualitate față de artistul favorit | Cu cât timp înainte ajung fanii unui artist | Un eveniment |
| Preferințe declarate vs. comportament | Câți dintre cei care au ales artistul au fost efectiv la scenă | Un eveniment |
| Timp la porți | Cât durează trecerea prin zona de intrare, ca estimare a cozii | Un eveniment |
| Captare pe promenadă | Câți dintre cei care trec pe lângă o atracție se și opresc | Câteva zile de promenadă |
| Conversie promenadă → bilet | Câți vizitatori de promenadă ajung să înregistreze un bilet | Un sezon |
| Vizitatori care revin | De câte ori revine același cont într-un sezon | Un sezon |
| Segmente de public | Tipare de comportament: „vine devreme”, „doar headliner”, „promenadă seara” | Un sezon |

### Predicții

| Predicție | La ce folosește | Date în plus |
| --- | --- | --- |
| Ocupare pe zonă în următoarele 30–120 de minute | Mutarea personalului înainte de aglomerație | Programul și sosirile aflate pe drum |
| Ora de golire | Până când păstrăm personal noaptea | Istoricul serilor cu artiști similari |
| Sosiri pe intervale în ziua evenimentului | Dimensionarea porților și a parcării | Vreme, trafic, ziua săptămânii |
| Audiență pe artist | Alegerea scenei și a orei | Preferințe declarate, calibrate cu prezența reală |
| Necesar de personal pe zonă și tură | Planificarea turelor cu zile înainte | Prognoza de ocupare |
| Risc de aglomerare | Alertă înainte ca o zonă să depășească densitatea sigură | Capacitatea zonelor |
| Rata de neprezentare | Câți din cei cu bilet nu vin | Vânzări de bilete |
| Prezență pe promenadă în zilele fără festival | Program și personal în zilele obișnuite | Vreme, vacanțe, programul scenei centrale |
| Cerere la baruri și mâncare | Stocuri și personal la puncte de vânzare | Date de vânzări de la casele de marcat |
| Scenarii „ce-ar fi dacă” | Efectul mutării unui artist pe altă oră sau scenă | Simulatorul calibrat pe date reale |

### Cum le construim fără să promitem prea mult

1. Fiecare predicție pornește de la o bază simplă: media istorică pe oră și zi a săptămânii, corectată cu ce se vede în ziua respectivă.
2. Fiecare predicție se compară automat cu realitatea, iar eroarea ei apare în rapoarte. Biletele scanate rămân reperul.
3. Un model mai complex înlocuiește baza doar dacă o bate măsurabil pe date pe care nu le-a văzut.
4. Panourile și uneltele MCP afișează mereu un interval, nu o singură cifră.

În demo, predicțiile rulează pe date simulate. Asta dovedește că fluxul funcționează, nu că cifrele sunt corecte, iar în pitch merită spus deschis.

Segmentele de public și probabilitatea de revenire înseamnă profilare în sensul GDPR. Rămân la nivel de grup, cer un acord separat și intră în evaluarea de impact.

## Riscuri și întrebări deschise

Cele mai mari riscuri sunt adopția și precizia, nu codul.

| Risc | Efect | Ce facem |
| --- | --- | --- |
| Demo-ul depinde de internetul de la hackathon și de serverul de acasă | Panouri goale în fața juriului | Variantă locală pe laptop, repetată dinainte; înregistrare video de rezervă |
| GPS imprecis în mulțime și lângă structuri | Vizite atribuite zonei greșite | Zone mari, reguli de confirmare, eroare GPS simulată, un test pe teren real |
| Datele simulate par prea „curate” | Echipa Nibiru nu are încredere în cifre | Zgomot GPS, incidente de rețea în scenariu, etichetă vizibilă „date simulate” |
| Senzorul simplu nu distinge intrarea de ieșire | Ocuparea din senzori nu se poate calcula | Culoare separate sau doi senzori în serie; la demo, doar numărător de treceri |
| Agenții produc cod care trece testele, dar greșește logica | Cifre false în panouri | Testele de aur, doi verificatori pe zonele sensibile, revenire automată |
| Agenți fără aprobare umană | O schimbare proastă ajunge în `main` | Coada de merge, pipeline-ul de noapte, niciun secret și niciun deploy direct la agenți |
| Puțini vizitatori acceptă localizarea „Întotdeauna” (după demo) | Eșantion mic, cifre instabile | Scalare pe senzori și bilete scanate; marje de eroare afișate |
| Consum de baterie și App Review (după demo) | Dezinstalări, lansare întârziată | Cele trei trepte de localizare; funcții pentru vizitator bazate pe locație |

Întrebări la care am nevoie de răspunsul tău:

- [ ] Regulamentul hackathonului permite cod scris înainte de start?
- [ ] În ce repo lucrăm și cine pornește agenții?
- [ ] Unde ancorăm harta demo: pe coasta de lângă Costinești sau peste un loc deschis de lângă hackathon?

## Surse

- [Program și locații Nibiru](https://zilesinopti.ro/nibiru/), Zile și Nopți
- [GDPR Guide to National Implementation: Romania](https://www.whitecase.com/insight-our-thinking/gdpr-guide-national-implementation-romania), White & Case
- [Romania approves draft law creating stricter rules for protecting children online](https://cms.law/en/rou/legal-updates/romania-approves-draft-law-creating-stricter-rules-for-protecting-children-online), CMS
- [Guideline 5.1.1(ii): Write clear purpose strings](https://developer.apple.com/help/app-review/guideline-reference/5-1-1-purpose-strings), Apple App Review Help

* [The 2026-07-28 Specification](https://blog.modelcontextprotocol.io/posts/2026-07-28/), Model Context Protocol Blog
* [Changelog al specificației MCP](https://modelcontextprotocol.io/specification/latest/changelog), modelcontextprotocol.io

- [Cloudflare Tunnel: configurare și porturi](https://developers.cloudflare.com/tunnel/configuration), Cloudflare Docs

* [Beach, Please! 2025: programul pe zile](https://www.euronews.ro/articole/beach-please-2025-bilete-line-up-program-pe-zile-check-in-plata-reguli), Euronews România

- [Watermelon UI](https://ui.watermelon.sh/), biblioteca de componente React folosită ca inspirație
