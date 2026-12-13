# Planul pentru semifinală: agentul de operațiuni

Hackathonul a început pe 12 decembrie 2026. În seara aceleiași zile produsul s-a schimbat: nu mai prezentăm un panou cu fluxul mulțimii, ci un agent AI de operațiuni supravegheat de om (decizia și motivele ei sunt în `docs/00-rezumat-decizii.md`). Acest fișier ține planul nou. Planul dinainte rămâne la sfârșit, pentru că explică tot codul care există.

Se construiește un singur fir cap-coadă care se vede: agentul observă pe cifre o problemă care urmează, hotărăște, omul acceptă dintr-o apăsare, mulțimea de pe hartă reacționează, iar scorul serii arată diferența. Restul fișierelor din `docs/` descriu produsul complet: ia din ele detaliile de care ai nevoie, dar construiește doar ce este în tabelul de mai jos.

## Ce intră acum și ce așteaptă

| Piesă | Intră acum | Așteaptă (pentru finală) |
| --- | --- | --- |
| Agentul | Bucla din backend pe API-ul Claude: declanșatoare din detectorul de situații, context compact construit de cod, acțiuni doar prin unelte, rezultatul măsurat după zece minute ale serii | Învățare din serile trecute, mai multe evenimente deodată |
| Cifrele pentru agent | Tabloul operațional primit de la simulator, personalul necesar pe fiecare poartă, detectorul de situații, toate calculate de cod | Praguri reglate pe date reale |
| Limite și autonomie | Limitele în cod, cele două trepte de autonomie, anularea, expirarea propunerilor neacceptate | Jurnal de audit pe utilizator |
| Supraveghere | O pagină în aplicația de staff: fluxul de decizii cu Acceptă, Respinge și Anulează, modul agentului, cardurile porților, scorul, chatul | Autentificare reală, istoric pe mai multe seri |
| Simulator | Trimite tabloul operațional, execută comenzile agentului și ale omului, arată cine a dat fiecare comandă, vizitatorii reacționează la notificări, seara `seara-agent`, scorul în trei moduri; la urmă și opțional, „ce-ar fi dacă” (S7) | — |
| Zone de apropiere | În contract, pe hartă, în simulator, în backend și în panou; pe telefon, potrivirea se face pe dispozitiv | Test pe teren cu GPS real |
| MCP | Unelte de citire pentru situație, personalul pe poartă, tabloul operațional și decizii | Unelte de acțiune, acceptarea deciziilor din Claude |
| Demo | Scenariul în cinci momente, prezentarea adusă la zi, varianta locală pe laptop, lista pentru oameni | — |

Tot ce era deja construit rămâne în `main` și merge mai departe: aplicația iOS, ingestia, cifrele, prognoza, hărțile, cele șase unelte MCP de citire. Ce era amânat pentru finală în planul vechi rămâne amânat.

## Cum se lucrează în pivot

Patru fire de lucru merg în paralel. Fiecare director are un singur fir care scrie în el; alt fir lucrează acolo doar după ce anunță exact fișierele:

| Fir | Directoare | Ce livrează |
| --- | --- | --- |
| Agent | `contracts/`, `backend/` | Contractele C1 și C2, cifrele pentru agent, limitele, bucla agentului, chatul, uneltele MCP |
| Simulator | `simulator/`, `map/` | Legătura cu backendul, seara `seara-agent`, scorul, zonele de apropiere pe hartă și în motor |
| Rest | `web/`, `ios/`, `docs/`, `design/`, `infra/` | Documentația pivotului, pagina de supraveghere, zonele de apropiere pe telefon și în panou, demo-ul |
| Restanțe | `sensors/`, `.github/`, trierea issue-urilor | CI pe PR-uri, seara de aur în testele backendului, defectele vechi, vânătoarea de defecte pe `main` |

Fiecare task trece prin aceiași pași: specificație cu criterii de acceptare numerotate, implementare cu testele scrise întâi, verificare de către alt agent cu context curat, rularea comenzilor de verificare pe ramura unită cu `main`, apoi integrare. Un PR care atinge contracte, migrări, autentificare, cod de localizare sau date personale primește și un al doilea verificator, Fable. După două verificări picate, taskul trece la arbitru (Fable). Pe durata pivotului, aceste reguli înlocuiesc varianta scurtă din `docs/12-agenti-ci.md`.

Două contracte leagă firele. Până când unul este înghețat, cine îl consumă lucrează la ce nu depinde de el.

| Interfață | Ce conține | O definește | O folosesc |
| --- | --- | --- | --- |
| **C1** Operațiuni și agent | Tabloul operațional, coada de comenzi, personalul pe poartă, situația, deciziile, modul, regulile permanente, chatul, uneltele MCP noi | Agent | Simulator, Rest |
| **C2** Zone de apropiere | Zona pe evenimentul `approach`, zonele în hartă, sosirile pe poartă | Agent | Simulator, Rest |

Pe lângă ele, firul Simulator definește harta cu zonele de apropiere (după C2) și ce face fiecare comandă, cu motivele ei de refuz (odată cu C1).

Starea în noaptea de 13 decembrie:

- **C1 este în `main`** (PR #252); `docs/13-mcp.md` îi folosește numele. **C2 este în `main`** (PR #379): `approach_zone_id` pe evenimentul `approach` și publicul pe drum pe intrări în `GET /approach-rings`. Backendul primește câmpul, dar nu numără încă sosirile pe poartă din zone (#103).
- **Zonele de apropiere:** cele patru zone sunt în harta demo (PR #384). Telefonul potrivește zona pe dispozitiv și trimite doar id-ul ei (R11, PR #382), în spatele setării `APPROACH_ZONES_ENABLED`, oprită implicit; textele de permisiune spun deja ce se trimite. Panoul are blocul „Spre intrări” în vederea „Drum” (R12, PR #383), care apare când serverul trimite lista pe intrări. Nimic din acestea nu a fost încercat pe un telefon pe teren sau pe un backend care întoarce lista.
- **Pagina de supraveghere este în `main`**, în spatele flagului `AGENT_UI`: fluxul, modul, porțile și scorul (R1–R4, PR #296), legătura de la o decizie la hartă (R5, PR #342) și citirea datelor reale prin rutele serverului panoului, cu PIN-ul operatorului pe comenzi (R6, PR #356). Chatul „Întreabă agentul” (R7) și personalul citit din tabloul operațional (R8) au intrat cu PR #364. Nimic din acestea nu a rulat încă pe un backend cu agentul pornit.
- **Retrimiterea după golirea serii** de pe telefon este în `main` (#76, PR #289); nu a fost încercată pe un telefon real.
- **Rezerva locală** (`infra/local.sh`) este în `main` (PR #300); #96 rămâne deschis până la o pornire reală, cronometrată.
- **Scorul unei seri din simulator** este în `main` (PR #290). Comparația în trei (fără dispecer, cu dispecer, cu agent) nu este încă de încredere: cele trei rulări nu joacă aceeași seară (#309), deci diferențele dintre ele nu se arată ca rezultat până la reparație.
- **Din backendul agentului** au ajuns în `main` tabelele lui, `/data-quality` și `/pois` (PR #308), apoi tabloul operațional (`PUT /v1/simulation/operations`, `GET …/operations`, mesajul live `operations_updated`), coada de comenzi pentru simulator și necesarul pe porți (`GET …/gate-staffing`) (PR #337). Apoi au intrat situația, modul și regulile (PR #358), limitele, deciziile și bucla agentului (PR #386), chatul (PR #385) și cele șapte unelte MCP de citire ale agentului (PR #378). Agentul hotărăște doar cu `AGENT_ENABLED=1` și cu cheia Claude în mediul backendului; pe server sunt puse amândouă, iar modul („Oprit”, „Supravegheat”, „Autonom”) îl alege omul din panou. Pagina de supraveghere a fost încercată cap-coadă pe un backend cu reguli fixe în locul modelului: fluxul pe viu, modul, „Acceptă”, „Respinge”, „Anulează” și „Oprit”. O seară întreagă cu modelul real, comparația în trei și latențele nu au fost măsurate.
- **Din simulator** au ajuns în `main` trimiterea tabloului operațional, citirea și aplicarea comenzilor din coada backendului, fila „Agent” din camera de control și scenariul `seara-agent` (PR #354). Trimiterea și coada pornesc doar cu `FESTFLOW_OPERATIONS=1` în mediul simulatorului; `infra/compose.yaml` îl ia din `infra/.env` (PR #361), iar pe server este pornit. Au intrat apoi mutarea și eliberarea angajaților prin comandă (PR #360), notificarea la care vizitatorii reacționează (PR #372) și `seara-grea`, o seară cu multe necazuri deodată, care cere toate acțiunile agentului (PR #397). Acestea nu au fost verificate independent.
- **Povestea „Festivalul tău”** din aplicație se construiește din vizitele trimise de server și este în `main` (PR #318); nu a fost încercată pe un telefon real.
- **Verificările automate (CI)** rulează pe `main` (PR #242), iar prima rulare complet verde este la `c45f469`. Nimic nu blochează butonul de integrare, deci verificările se citesc cu `gh pr checks` înainte de fiecare integrare.

## Valurile

După fiecare val, `main` ține un demo care merge. Ramurile de domeniu intră în `main` prin PR cel târziu la două ore.

| Val | Agent | Simulator | Rest |
| --- | --- | --- | --- |
| 0 | Contractul C1 | Testul de determinism și jurnalul de comenzi; #135; seara `seara-agent`; scorul; reacția vizitatorilor la o notificare; cine a dat comanda | Pivotul în `CLAUDE.md` și `docs/` |
| 1 | O singură migrare pentru tot; tabloul operațional; coada de comenzi; personalul pe poartă; detectorul de situații; #62 și #65 | Trimite tabloul operațional; execută comenzile din coadă; fila „Agent” din camera de control; punctul de verificare K1 | Pagina de supraveghere pe date de probă, în spatele unui flag oprit |
| 2 | Limitele și executorul; API-ul de decizii; bucla agentului; chatul; uneltele MCP | Punctele de verificare K2 și K3 | Pagina legată la backend; chatul; personalul citit din backend; turul „Demo”; testul de fum al paginii |
| 3 | Contractul C2; sosirile pe poartă din zonele de apropiere (#103); evaluarea în trei moduri; latența măsurată | Zonele de apropiere pe hartă (#102) și în motor (#105); vederea „Pe drum” | Zonele de apropiere pe telefon (#104) și în panou (#106); #76, făcut mai devreme |
| 4 | — | „Ce-ar fi dacă”, dacă rămâne timp | Scenariul de demo (#95), prezentarea, varianta locală (#96), lista pentru oameni |

Firul de restanțe lucrează în afara valurilor: întâi B1–B4, apoi caută defecte în `main` după fiecare val.

Puncte de verificare între fire:

| Punct | Ce se rulează | Trece când |
| --- | --- | --- |
| **K1** Tablou operațional și coadă de comenzi | Backend local, simulatorul cu `--publish` spre el, seara `seara-agent` | Backendul arată tabloul operațional; o comandă pusă în coadă este aplicată de simulator și confirmată; una refuzată se întoarce cu motivul |
| **K2** Bucla agentului | La fel, cu agentul pornit pe un model înregistrat | Apare o decizie, comanda ei se aplică pe hartă, rezultatul este măsurat |
| **K3** Supraveghere | La fel, cu panoul pornit | Fluxul arată decizia; Acceptă, Respinge și Anulează merg; trecerea agentului pe „Oprit” oprește deciziile noi |
| **K4** Personal pe poartă din zonele de apropiere | La fel, cu zonele de apropiere în hartă | Pe fiecare poartă, sosirile, necesarul și prezenții se potrivesc între adevărul din simulator și backend, într-o toleranță pe care firele Agent și Simulator o stabilesc și o scriu aici |
| **K5** Demo | Scenariul de demo, cap-coadă, de două ori | Nicio intervenție de mână, în niciuna dintre rulări |

## Taskuri și modele

Implementarea și verificarea se fac cu Opus 5.5 (`claude-opus-5-5`). La taskurile complexe, proiectarea, invarianții și cazurile de test le scrie întâi Fable (`claude-fable-5-2`); unde scrie „Fable”, și implementarea e a lui. „+V2” înseamnă al doilea verificator, Fable, obligatoriu. Unde eticheta `model:` a unui issue spune altceva, hotărăște acest tabel.

| Nr. | Task | Model | Val |
| --- | --- | --- | --- |
| C1 | Contractul de operațiuni și agent | Fable, +V2 | 0 |
| A0 | Migrarea unică: tabloul operațional, coada de comenzi, deciziile, regulile permanente, modul | Fable, +V2 | 1 |
| A1 | Tabloul operațional: primire, citire, vechime | Opus 5.5 | 1 |
| A2 | Coada de comenzi: punere, citire pe secvență, rezultate, expirare | Opus 5.5 | 1 |
| A3 | Personalul necesar pe poartă, cu aceeași regulă ca dispecerul | Proiectare Fable, Opus 5.5, +V2 | 1 |
| A4 | Detectorul de situații, cu praguri exacte | Proiectare Fable, Opus 5.5 | 1 |
| A5 | Restanțe: `/data-quality` (#62) și `get_pois` (#65) | Opus 5.5 | 1 |
| A6 | Limitele și executorul, fără model: permis, cere accept sau refuzat; comanda inversă pentru anulare | Proiectare Fable, Opus 5.5, +V2 | 2 |
| A7 | API-ul de decizii: listă, accept, respingere, anulare, mod, reguli permanente, mesajul live `decision` | Opus 5.5 | 2 |
| A8 | Bucla agentului pe API-ul Claude | Fable, +V2 | 2 |
| A9 | Chatul: răspuns în flux, doar unelte de citire | Opus 5.5 | 2 |
| A10 | Uneltele MCP noi, peste aceleași servicii | Opus 5.5 | 2 |
| C2 | Contractul zonelor de apropiere | Fable, +V2 | 3 |
| A11 | Sosirile pe poartă din zonele de apropiere (#103), evaluarea în trei moduri, latența | Proiectare Fable, Opus 5.5, +V2 | 3 |
| S0 | Testul de determinism și jurnalul de comenzi | Proiectare Fable, Opus 5.5, +V2 | 0 |
| S8 | Un artist întârziat nu mai împinge concertele peste închidere (#135) | Opus 5.5 | 0 |
| S4 | Seara `seara-agent` (#134) | Proiectare Fable, Opus 5.5 | 0 |
| S5 | Scorul rulat fără interfață și valorile de referință păstrate | Opus 5.5 | 0 |
| S3 | Vizitatorii cu aplicație reacționează la o notificare | Proiectare Fable, Opus 5.5 | 0–1 |
| S9 | Cine a dat comanda: regulă, agent sau om, în jurnal și pe hartă | Opus 5.5 | 0 |
| S1 | Trimiterea tabloului operațional către backend | Opus 5.5 | 1 |
| S2 | Executarea comenzilor din coadă, cu motivele de refuz | Proiectare Fable, Opus 5.5, +V2 | 1 |
| S10 | Fila „Agent” din camera de control | Opus 5.5 | 1 |
| S6 | Zonele de apropiere pe hartă (#102) și în motor (#105), vederea „Pe drum” | Proiectare Fable, Opus 5.5 | 3 |
| S7 | „Ce-ar fi dacă”: ramificarea serii și diferența de scor | Fable | 4, opțional |
| R0 | Pivotul în `CLAUDE.md` și `docs/` | Fable, +V2 | 0 |
| R1 | Fluxul de decizii | Proiectare Fable, Opus 5.5 | 1 |
| R2 | Modul agentului și starea lui, regulile permanente | Opus 5.5 | 1 |
| R3 | Cardurile porților | Opus 5.5 | 1 |
| R4 | Banda de scor | Opus 5.5 | 1 |
| R5 | Legătura dintre o decizie și hartă | Opus 5.5 | 1 |
| R6 | Datele reale în pagină, prin rutele serverului Next.js | Opus 5.5, +V2 | 2 |
| R7 | Chatul, ca sertar | Opus 5.5 | 2 |
| R8 | Personalul citit din backend; calculul din browser rămâne doar rezervă | Opus 5.5 | 2 |
| R9 | Turul „Demo” pe povestea nouă | Opus 5.5 | 2 |
| R10 | Testul de fum al paginii de supraveghere | Opus 5.5 | 2 |
| R11 | Zona de apropiere pe telefon (#104) | Proiectare Fable, Opus 5.5, +V2 | 3 |
| R12 | Vederea „Pe drum” în panou (#106) | Opus 5.5 | 3 |
| R13 | Aplicația retrimite biletul și favoriții după golirea serii (#76); în `main` | Opus 5.5 | 3 |
| R14 | Scenariul de demo (#95) | Fable | 4 |
| R15 | Prezentarea | Opus 5.5 | 4 |
| R16 | Varianta locală de rezervă (#96) | Opus 5.5 | 4 |
| R17 | Lista pentru oameni | Fable | 4 |
| B1–B4 | CI pe PR-uri (#94), uplinkul senzorului (#93), seara de aur în testele backendului (#67), seara implicită (#69) | Opus 5.5; regulile de comparare din #67 le scrie Fable; +V2 pe CI, pe #67 și pe contract | În afara valurilor |

## Ce se taie, dacă nu ajunge timpul

În această ordine: „ce-ar fi dacă”, zonele de apropiere pe telefon (le ține locul simulatorul), chatul, acțiunile care ajung la vizitatori.

Nu se taie: cifrele corecte, fluxul de decizii cu Acceptă și Anulează, limitele din cod, scorul în trei moduri și eticheta „Date simulate”.

## Ce poate face doar un om

Niciun task nu așteaptă după acestea; se pregătește tot ce se poate în jurul lor.

- Pornirea Docker pe laptopul de lucru și instalarea XcodeGen.
- Cheia API-ului Claude în mediul backendului, pe Mac mini și local pentru o rulare pe viu. Cheia nu intră niciodată în repo.
- Actualizarea serviciilor de pe Mac mini: agenții nu fac deploy.
- Instalarea aplicației pe iPhone-uri și testele pe telefon (#73, #74, #77), adăugarea MCP în Claude (#97), repetițiile (#98).

## Planul dinaintea pivotului

Tot ce urmează este planul inițial, de 10 ore, pe care s-a construit codul din `main`. Rămâne aici ca istoric: explică de ce arată componentele așa. Unde pivotul schimbă ceva, scrie mai jos.

- Din taskul 18, scenariul de demo este înlocuit de R14 și de seara `seara-agent` (S4); scenariul de aur (`seara-mica`) rămâne neschimbat.
- Taskul 25 (turul butonului „Demo”) rămâne în cod și este rescris pe povestea nouă în R9.
- Taskul 16 (uneltele MCP de citire) este continuat de A5 și A10.
- Taskul 23 (inelele de distanță) este continuat de zonele de apropiere (#101–#106).
- Redistribuirea personalului calculată în browser (panoul din taskurile 9 și 15) devine rezervă: cifrele vin din backend după R8.

### Ce intra și ce se amâna

| Piesă | Varianta de semifinală | Rămâne pentru finală |
| --- | --- | --- |
| Hartă și zone | Harta demo fixă, ca GeoJSON în repo | Editorul de zone din admin |
| Eveniment și program | Un eveniment ipotetic, cu programul Beach, Please! 2025 de pe Main Stage încărcat dintr-un fișier | Editarea programului din admin |
| Simulator | Scris în Python, lângă backend: telefoane virtuale cu bilet și favoriți, pe alei, o seară accelerată, marioneta trasă cu mouse-ul | Varianta Swift, cu `LocationCore` comun cu aplicația |
| Backend | Ingestie, vizite, ocupare pe zonă, timp petrecut, bilet sau promenadă, preferințe; acces cu un token fix | Conturi, bilete semnate |
| Panou | O singură pagină: harta live, contoare pe zone, cele trei curbe ale serii, cardurile pe artist, marioneta și iPhone-ul real trase pe hartă, sosirile care se văd pe zone, fără identitate. Două roluri: adminul vede redistribuirea personalului și trimite angajați să promoveze zonele care pierd public, angajatul răspunde la sondaj | Autentificare reală, modulele de configurare din admin, rapoartele |
| MCP | Șase unelte de citire: ocupare, timp pe zonă, sosiri, ore de vârf și prognoza pe artist, bilet sau promenadă, calitatea datelor | Paritatea completă, uneltele de acțiune |
| Aplicația iOS | Trei ecrane: scanarea biletului, programul cu alegerea artiștilor, harta cu statisticile mele; trimite evenimente reale și ETA, cu o coadă offline simplă; pe iPhone-urile conectate, notificări despre activările din apropiere | Notificări automate, trimise de server, când scade engagement-ul la o activare, atracții cu galerie, setări, coadă offline robustă |
| Predicție | Ore de vârf din preferințe, corectate live cu ETA; un card pe artist | Calibrare pe date reale, intervale de încredere |
| Senzor | Un endpoint care primește treceri și un contor în panou; senzori virtuali din simulator, cel real dacă e gata | Puntea, direcția, calibrarea |
| Agenți și CI | Agenți Fable pe taskurile complexe și agenți Opus 5.5 pe rest, pe directoare separate, cu verificare încrucișată și CI cu lint, teste și scenariul de aur | Coada de merge, arbitrul, pipeline-ul de noapte |

Cea mai mare tăietură este simulatorul: la semifinală, telefoanele virtuale nu rulează același cod ca iPhone-ul, ci produc același format de evenimente. Este suficient pentru demo și elimină riscul de a porni Swift pe Linux sub presiune.

### Baza: ce era gata

Punctele nebifate blochează restul, deci se fac primele, în paralel. Contractele au prioritate: ingestia, simulatorul, panoul și aplicația depind de ele.

- [x] Repo cu structura de directoare și ramurile de domeniu
- [x] Docker Compose pe Mac mini: un API care răspunde, PostgreSQL cu PostGIS, Redis, o pagină web provizorie
- [x] Tunelul Cloudflare cu cele două adrese: `https://api.andreinita.com` și `https://festflow.andreinita.com`
- [x] **Contractele:** formatul evenimentelor, endpoint-urile, schemele uneltelor MCP
- [x] Harta demo ca GeoJSON: zone, alei, porți, senzori (`map/demo-map.geojson`, formatul în `map/README.md`)
- [ ] Programul Beach, Please! 2025 de pe Main Stage ca fișier de date
- [x] Proiectul web cu Tailwind, shadcn/ui, variabilele de temă și scheletul de dashboard
- [ ] Proiectul Xcode gol, instalat pe ambele iPhone-uri, cu permisiunea de localizare „Întotdeauna” acordată
- [ ] Un server MCP cu o singură unealtă, adăugat în Claude și apelat o dată
- [x] CI minim, verde
- [ ] Cele două adrese verificate de pe un telefon cu date mobile

Cine termină un punct îl bifează aici, în același PR.

### Cele 10 ore

| Interval | Ce se construiește | Ce trebuie să meargă la final |
| --- | --- | --- |
| Orele 0–2 | Ingestia, simulatorul minimal, harta live în panou; în aplicație, scanarea biletului și programul | Puncte care se mișcă pe hartă; un bilet scanat arată programul |
| Orele 2–4 | Vizite, timp petrecut pe zonă, ocupare, bilet sau promenadă, marioneta; alegerea artiștilor în aplicație și în simulator | Muți un telefon și cifrele se schimbă pe loc; preferințele ajung în backend |
| Orele 4–6 | Curba prezisă din preferințe; ETA de la telefoanele pe drum; aplicația iOS trimite evenimente reale | Graficul arată vârfurile serii înainte să sosească cineva; un iPhone apare pe hartă |
| Orele 6–8 | Corecția cu ETA, cardurile pe artist, uneltele MCP, contorul de senzor | Prognoza se mișcă atunci când telefoanele întârzie; Claude răspunde cu cifra din panou |
| Orele 8–9 | Scenariul de demo, căderea de rețea, eticheta „date simulate”, finisaje vizuale | Demo-ul rulează cap-coadă fără intervenții |
| Orele 9–10 | Cod înghețat, două repetiții, înregistrare video de rezervă | Nimic nou nu mai intră după ora 9 |

Ce se taie primul, dacă rămânem în urmă: senzorul real, apoi ETA de pe iPhone, apoi uneltele MCP în afară de ocupare și prognoză. Nu se taie harta live, cifrele corecte, prognoza care se confirmă și repetițiile.

Regula care ține planul în picioare: la fiecare două ore, `main` conține un demo care merge. Dacă un interval întârzie, se taie din ce urmează, nu din ultima oră de repetiții.

### Taskurile inițiale și modelele lor

Taskurile complexe merg la agenți Fable (`claude-fable-5-2`), restul la agenți Opus 5.5 (`claude-opus-5-5`). Un task este complex dacă îndeplinește cel puțin una dintre condiții:

- de el depind alte componente: contracte, formatul datelor, decizii de arhitectură;
- poate trece testele și totuși să dea cifre greșite: vizite, timp petrecut, prognoză, scalare;
- ține stare sau timp: motorul de simulare, localizarea în fundal, coada offline;
- atinge mai multe directoare sau leagă componentele între ele.

Tot ce are o specificație clară și stă într-un singur director merge la Opus 5.5. Un task Opus care pică verificarea de două ori trece automat la Fable.

| Nr. | Task | Model | Când |
| --- | --- | --- | --- |
| 1 | Planificare, împărțirea în taskuri, arbitraj | Fable | Tot timpul |
| 2 | Contractele: formatul evenimentelor, endpoint-urile, schemele MCP | Fable | Acum |
| 3 | Structura repo-ului, Docker Compose, CI minim | Opus 5.5 | Acum |
| 4 | Harta demo ca GeoJSON și programul ca fișier de date | Opus 5.5 | Acum |
| 5 | Proiectul web cu temă, componente și scheletul de dashboard | Opus 5.5 | Acum |
| 6 | Proiectul Xcode gol și serverul MCP cu o unealtă | Opus 5.5 | Acum |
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
| 20 | Puntea care mută iPhone-ul real acolo unde îl tragi pe hartă (`docs/09-simulator-harta-demo.md`) | Opus 5.5 | Orele 4–8 |
| 21 | Mesajul live cu sosirile pe zone, fără identitate: contractul și calculul din backend (`docs/07-panouri-web-design.md`) | Fable | Orele 4–8 |
| 22 | În panou: iPhone-ul tras pe hartă, numărul pe fiecare zonă și sosirile care se văd | Opus 5.5 | Orele 6–8 |
| 23 | Inelele de distanță pe hartă, din kilometru în kilometru de la 5 la 1 km: cât de aproape de intrare sunt cei aflați pe drum, în panou și în aplicație (`docs/05-localizare-geofencing.md`) | Fable | După taskul 14 |
| 24 | În aplicație, pe iPhone-urile conectate: notificare despre activările din apropierea vizitatorului (`docs/07-panouri-web-design.md`) | Fable | După taskul 13 |
| 25 | Butonul „Demo”: un tur care pornește seara, aduce un val la o poartă și arată singur funcțiile, cât prezentăm (`docs/09-simulator-harta-demo.md`) | Fable | Acum |
| 26 | În aplicație: zonele colorate după cât de aglomerate sunt, orientativ (`docs/04-aplicatia-ios.md`) | Opus 5.5 | Acum |
| 27 | În aplicație: activările care te interesează, cu un interval ales, și anunțul „e mai liber acum”, eșalonat ca să nu ajungă toți odată (`docs/07-panouri-web-design.md`) | Fable | După taskul 24 |
| 28 | Recomandări de activări după profil (vârstă, gen), doar cu acord separat (`docs/07-panouri-web-design.md`, `docs/10-gdpr-app-store.md`) | Fable | Pentru finală |

Treisprezece taskuri merg la Fable și cincisprezece la Opus 5.5. Taskurile 7, 11 și 14 sunt în lanț și formează drumul critic, deci pornesc primele și nu așteaptă după nimic altceva.

Verificarea se face încrucișat: taskurile Opus sunt verificate de alt agent Opus, iar taskurile Fable și tot ce ține de cifre sunt verificate de un agent Fable cu context curat.
