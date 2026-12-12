# Planul pentru semifinală: 10 ore, în desfășurare

Hackathonul a început pe 12 decembrie 2026. Orele din acest plan se numără de la start.

În 10 ore nu se construiește tot planul. Se construiește un singur fir cap-coadă care se vede: telefoane care se mișcă pe hartă, cifre care se schimbă live, o prognoză a orelor de vârf care se confirmă pe parcurs și Claude care răspunde cu aceleași cifre. Restul fișierelor din `docs/` descriu produsul complet: ia din ele detaliile de care ai nevoie, dar construiește doar varianta de semifinală de mai jos.

## Ce intră și ce se amână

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

## Baza: ce e gata și ce se termină acum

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
- [ ] CI minim, verde
- [ ] Cele două adrese verificate de pe un telefon cu date mobile

Cine termină un punct îl bifează aici, în același PR.

## Cele 10 ore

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

## Taskuri și modele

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
