# Simulare și harta demo

Demo-ul folosește trei feluri de „telefoane”, de la multe și virtuale la puține și reale, toate vizibile pe aceeași hartă demo. Cheia este ca telefoanele virtuale să ruleze același cod de localizare ca iPhone-ul.

## Același cod pe iPhone și în simulator

Logica de localizare se împarte în două pachete:

- `LocationCore` este Swift pur: în ce zonă cade un punct, regulile de confirmare, vizitele, coada offline. Nu știe nimic despre iOS.
- `LocationEngine` este stratul subțire de iOS care ia punctele din Core Location și le dă nucleului.

Swift rulează și pe Linux, deci simulatorul de flotă pornește mii de instanțe `LocationCore` în Docker, pe Mac mini, fiecare alimentată cu un traseu în loc de GPS. Ce apare în panou pentru un telefon virtual este exact ce ar produce un iPhone pe același traseu.

## Cele trei feluri de telefoane

| Fel | Ce este | Câte | Ce demonstrează |
| --- | --- | --- | --- |
| Flotă virtuală | Telefoane virtuale conduse de un scenariu: sosesc, își aleg destinațiile după preferințe, stau, pleacă | Sute sau mii | Volumul: ocupare, sosiri, plecări, prognoze |
| Telefon „marionetă” | Un telefon virtual pe care îl tragi cu mouse-ul pe hartă, direct în panou | 1–3 | Cauză și efect, pe loc: îl muți de la bar la scenă, cronometrul unei zone se oprește și pornește al celeilalte |
| iPhone real cu locație controlată | Aplicația adevărată, pe un iPhone ținut în mână; noi alegem pe hartă unde crede telefonul că este | 1–2 | Că aplicația reală face același lucru: statisticile personale se schimbă pe ecranul telefonului |

## Cum controlăm unde crede iPhone-ul că este

**Cerință:** în demo, cineva din echipă trage „iPhone 1” pe harta din panou, iar telefonul din mână se comportă ca și cum ar fi ajuns acolo: punctul lui albastru se mută, intră în zonă, cronometrul pornește și panoul îl numără. Juriul vede pe ecranul telefonului și pe panou același lucru, în același timp.

### Soluția aleasă: telefonul este mutat din afara aplicației

De pe un Mac, Xcode poate fixa locația unui iPhone la nivel de sistem. Aplicația nu știe că este mutată, deci rulează exact codul adevărat: Core Location, zonele, coada offline, trimiterea.

```
panou: tragi „iPhone 1”  →  API: ținta marionetei  →  puntea de pe Mac  →  iPhone  →  evenimente  →  panou
```

1. Panoul trimite ținta cu `POST /v1/simulation/puppets/{device_id}/move`, ca la orice marionetă.
2. O punte mică, pornită pe Mac-ul la care este legat telefonul, citește `GET /v1/simulation/puppets` și, când `sequence` crește, mută telefonul:

   ```bash
   xcrun devicectl device simulate location coordinate --device <udid> --latitude 43.9651 --longitude 28.6421
   ```

3. Aplicația primește noua poziție de la iOS și trimite evenimentele prin ingestia obișnuită.
4. La oprire, puntea rulează `simulate location clear`, altfel telefonul rămâne cu locația falsă.

Pentru un drum, nu un salt, există `simulate location route`, cu puncte intermediare și viteză. Comenzile sunt cele din Xcode 27.2. **Încă nu au fost încercate pe telefoanele noastre**; acesta este primul pas al taskului.

| Cale | Când o folosim | Ce îi lipsește |
| --- | --- | --- |
| Puntea cu `devicectl` | Varianta principală | Cere un Mac împerecheat cu telefonul și conexiunea păstrată tot timpul |
| Sursă de locație în aplicație: citește aceeași țintă de la server, în locul GPS-ului | Rezervă, dacă legătura cu Mac-ul cade sau telefonul pleacă din mână în mână | Nu trece prin Core Location. Stă doar în aplicația demo, în spatele unui feature flag |
| Traseu GPX pornit din Xcode | Ultima rezervă, cu traseul pregătit dinainte | Nu se poate schimba pe loc |

### Reguli

- **Datele lui sunt simulate.** Un iPhone cu locația controlată se înregistrează cu `virtual: true`, deși telefonul este fizic, și ca marionetă, prin `POST /v1/simulation/devices`, cu o etichetă de tipul „iPhone 1”. Dacă se declară `virtual: false`, serverul nu îl mai tratează ca marionetă.
- **O marionetă are un singur conducător.** Simulatorul mută doar marionetele create de el, iar puntea, doar iPhone-urile ei. Altfel același telefon ar trimite evenimente din două locuri.
- **După golirea serii** (`POST /v1/simulation/reset`), telefonul se înregistrează din nou, cu tot cu bilet, fiindcă telefoanele virtuale se șterg.
- **Regulile de vizită se aplică pe ceasul evenimentului.** Intrarea se confirmă după 2 minute în zonă, deci întârzierea pe care o vede juriul depinde de viteza serii:

  | Viteza serii | Confirmarea unei intrări durează | O vizită se închide după o tăcere de 30 de minute, adică |
  | --- | --- | --- |
  | 1× | 2 minute | 30 de minute |
  | 10× | 12 secunde | 3 minute |
  | 72× | sub 2 secunde | 25 de secunde |

  Pentru momentul cu iPhone-ul, 10× este un compromis bun. La 72×, telefonul trebuie să trimită un punct la cel mult 10 secunde reale, altfel este socotit plecat.
- **Reacția este imediată, cifra vine după confirmare.** Punctul de pe hartă se mută îndată ce sosește noua poziție; contorul zonei se schimbă când intrarea este confirmată.

**Gata înseamnă:** tragi „iPhone 1” din Berărie în Arena, la 10×, și în cel mult 15 secunde telefonul arată Arena, panoul anunță sosirea, iar timpul din Berărie s-a oprit.

## Harta

Demo-ul folosește o hartă proprie, reconstituită după harta oficială NIBIRU 2026 ([nibiru.net/harta](https://nibiru.net/harta)): aceleași locații, aceleași două intrări și aceleași alei principale, simplificate în zone destul de mari pentru GPS. Nu este planul oficial, dar echipa Nibiru își recunoaște complexul în ea.

![Harta demo · 9 zone, 177 de puncte de interes, 4 senzori, la scară](../map/demo-map.svg)

Cum e gândită:

- **La scară, pe locul real.** Complexul are cam 575 pe 460 m și este așezat peste conturul real de lângă Costinești, rotit cu 20° față de nord, ca pe harta oficială. Cea mai mică zonă, The Fool, are 41 m lățime, deci toate sunt peste pragul de 30–40 m cerut de GPS.
- **Nouă zone.** Nibiru Arena, Scena centrală, Berăria, The Fool, Hype Play, Parcul de distracții, Muzeul Planetelor, Space Theatre și Food Corner. Standurile lipite din Food Corner și Fashion Street sunt o singură zonă.
- **Puncte de interes.** Standurile, toaletele, barurile și activările partenerilor de pe harta oficială, 177 în total, sunt puncte, nu zone: un stand de 5 m este sub ce poate deosebi GPS-ul. Se arată pe hartă și se leagă de zona în care se află, dar nu produc vizite; lista, categoriile și ce se poate măsura corect la ele sunt în `map/README.md`.
- **Două publicuri.** Arena și The Fool (sala de comedie) cer bilet; restul e acces liber. Un telefon fără bilet care intră în Arena e un caz de test, nu o eroare.
- **Promenada.** Tot ce este în perimetru și nu ține de o zonă este promenadă cu acces liber.
- **Patru senzori.** Câte unul la cele două intrări în complex (Vest, dinspre calea ferată, și Est, dinspre mare) și unul la poarta Arenei, toți trei virtuali, plus cel real, la **intrarea personalului**, în spatele Arenei. Nicio alee nu duce la ea, deci simulatorul nu trimite pe nimeni acolo: cifra ei vine numai de la oamenii care trec prin fața senzorului, ca juriul să vadă că funcționează. Nu intră în factorul de scalare.
- **Perimetrul.** Linia întreruptă este geofence-ul: în afara ei, un vizitator fără bilet nu este urmărit deloc.
- **Aleile.** Bulevardul de nord, bulevardul de est și axa centrală leagă cele două intrări; fiecare zonă se leagă de ele printr-o alee scurtă. Telefoanele virtuale merg doar pe alei, cu viteză de pieton și cu o eroare GPS adăugată de 5–15 m.

Harta este definită în metri, față de un punct de ancorare, și se exportă ca GeoJSON pentru aplicație, simulator și panouri. Ancora se poate muta: pe coasta de lângă Costinești, ca să arate ca locul real, sau peste un spațiu deschis de lângă hackathon, ca cele două iPhone-uri să poată fi plimbate efectiv prin zone.

## Scenariul unei seri

Un fișier de scenariu descrie seara: câți vizitatori, câți cu bilet și câți doar pe promenadă, curba sosirilor, programul artiștilor și preferințele fiecărui vizitator virtual. Simulatorul o derulează accelerat, de exemplu o seară întreagă în 10 minute.

Fiecare vizitator virtual decide singur unde merge: la scenă când cântă un artist favorit, la bar între concerte, spre ieșire după ultimul favorit. Așa prognoza pe artist poate fi comparată în demo cu „realitatea” simulată.

În scenariu se pot injecta incidente: rețeaua cade trei minute, un artist întârzie, o poartă se închide. Același scenariu fix este și testul de aur din CI.

## Simulatorul ca lume a agentului

După pivotul din 12 decembrie 2026 (`docs/00-rezumat-decizii.md`), simulatorul este lumea în care acționează agentul de operațiuni și locul în care deciziile lui primesc un scor. Ce urmează se construiește acum (taskurile S0–S10 din `docs/01-semifinala.md`), după contractul C1, care este în `main`; detaliile de protocol se scriu întâi în `simulator/PROTOCOL.md`.

**Ce exista deja.** Dispecerul automat (`simulator/src/festflow_sim/engine/dispatch.py`) lucrează la 30 de secunde ale serii: calculează necesarul de angajați la porți, zone, alei și incidente, mută oamenii după regulile din `simulator/README.md`, notează fiecare decizie cu motivul ei și ține un scor. Necesarul se calculează și cu dispecerul oprit. Aceeași sămânță și aceleași comenzi la aceleași ore ale serii dau aceeași seară, la orice viteză.

**Tabloul operațional.** Simulatorul trimite backendului ce ar ști un centru de operațiuni: porțile (deschise sau nu, culoare, angajați, coadă, timp de așteptare), posturile cu oamenii prezenți, pe drum și necesari, incidentele deschise, rezerva de personal pe roluri și scorul. Sunt date operaționale, marcate ca simulate. Pleacă pe ceasul serii, nu pe cel real, ca să nu inunde la viteză mare. Backendul nu primește nimic din adevărul simulatorului pe care un sistem real nu l-ar avea; excepția este scorul, etichetat ca fiind al simulatorului. Scorul ajunge doar în banda de scor și în `get_operations`; nu intră în contextul agentului și nu declanșează decizii. Necesarul pe post din tablou îl calculează dispecerul; pentru porți, agentul folosește necesarul calculat de backend din date măsurate (`docs/13-mcp.md`).

**Coada de comenzi.** Simulatorul nu primește conexiuni: întreabă el backendul ce comenzi are de executat, cum face deja pentru marionete, le aplică la o oră a serii și răspunde „aplicată” sau „refuzată”, cu motivul. Cu o excepție, comenzile sunt cele pe care le are deja camera de control: mutarea și eliberarea angajaților, culoarele și deschiderea unei porți, câți oameni servesc la un stand și deschiderea lui, închiderea unei zone sau alei, pornirea și oprirea dispecerului. Notificarea vizitatorilor dintr-un loc este o comandă nouă (S3). O comandă aplicată de două ori are efectul uneia; una rămasă dintr-o seară repornită este refuzată, pentru că fiecare rulare are un identificator al ei. Fiecare comandă aplicată intră într-un jurnal, cu ora serii și cu autorul ei, din care seara se poate rula din nou la fel (S0).

**Cine a dat comanda.** Fiecare comandă poartă autorul ei: regulă (dispecerul), agent sau om. Jurnalul, inspectorul de personal și harta îl arată, ca sala să vadă care mutări au fost ale agentului. Angajații trimiși de agent rămân la post ca aceia trimiși de mână, până sunt eliberați sau până când decizia este anulată. Backendul îi eliberează singur la 30 de minute ale serii după mutare, dar nu mai devreme de 120 de secunde reale, socotite la viteza din clipa mutării; cei trimiși la un incident rămân până se încheie incidentul.

**Vizitatorii reacționează.** La o notificare trimisă într-o zonă, la coada unei porți sau lângă un stand, o parte dintre vizitatorii cu aplicație își schimbă planul, după o setare. Cei fără aplicație nu pot reacționa.

**Seara `seara-agent`.** O seară nouă, făcută să arate ce aduce anticiparea față de reflexe; `seara-demo` și `seara-mica` (seara de aur) nu se schimbă. Momentele ei:

| # | Momentul | Ora serii | Timp real de la pornire | Viteza | Ce se vede |
| --- | --- | --- | --- | --- | --- |
| 1 | `tren` | 18:40–19:25 | 0:34 | 24× între 18:38 și 19:12 | Un tren anunțat la 18:40 aduce 1.200 de oameni la Acces rapid Est între 19:00 și 19:07 |
| 2 | `poarta` | 19:45–20:20 | 2:25 | 24× între 19:43 și 20:12 | Acces rapid Vest se blochează 12 minute, cu 1.500 de oameni în fața lui; coada ocolește spre Est |
| 3 | `baruri` | 20:40–21:15 | 3:59 | 24× între 20:38 și 21:00 | Două baruri din Nibiru Arena rămân cu câte un barman; barurile din Berărie sunt libere |
| 4 | `zona` | 21:35–22:25 | 5:18 | 72×, apoi 24× între 21:55 și 22:20 | Muzeul Planetelor pierde public; pe la 22:10 panoul îl trece la „Zone de promovat” |
| 5 | `medical` | 22:45–23:20 | 7:02 | 24× între 22:43 și 23:15 | Arena se umple și nu are niciun medic; la 23:00, o urgență cere doi |
| 6 | `intarziere` | 23:40–00:30 | 8:38 | 72× | A$AP Rocky începe la 00:15 în loc de 00:00 |

Scenariul își pune singur viteza: 240× până la 18:30 și după 00:30, 24× în ferestrele din tabel, 72× în rest. Toată seara ține 10 minute și 49 de secunde reale. La 24×, un apel de zece secunde la model costă patru minute ale serii, deci încape între primul semn și pagubă. Orele sunt cele din scenariu (`simulator/README.md`, „Seara agentului”); simulatorul le dă și ca listă (`hello.moments`), din care le citește turul demo.

**Scorul în trei moduri.** Aceeași seară, cu aceeași sămânță, se rulează de trei ori: fără dispecer, doar cu dispecer, cu dispecer și agent. Scorul este al simulatorului și se calculează din adevărul lui: acoperirea posturilor, minutele-om neacoperite, cea mai lungă așteptare la o poartă, incidentele rezolvate și pierdute, timpul mediu de răspuns. Primele două rulări se păstrează ca valori de referință, iar a treia se compară cu ele pe viu. Cifrele se raportează așa cum ies, și dacă agentul nu bate regulile.

**Zonele de apropiere.** Oamenii aflați pe drum trec prin zona de apropiere care duce la poarta lor (o gară, o parcare, o stație de navetă, un drum de mers pe jos) și trimit evenimentul `approach` cu identificatorul zonei, cum face și telefonul (`docs/05-localizare-geofencing.md`). Orele de sosire și porțile lor nu se schimbă: se adaugă evenimente, nu se replanifică nimeni. Harta demo are patru zone de apropiere, câte două pentru fiecare intrare în complex: `apropiere-vest-alee` și `apropiere-vest-gara` spre Acces rapid Vest, `apropiere-est-faleza` și `apropiere-est-statiune` spre Acces rapid Est (#102). Poarta Arenei și intrarea de personal nu au zone. Telefoanele virtuale nu trimit încă zona (#105).

## Desfășurarea demo-ului

Demo-ul are cinci momente și rulează pe `seara-agent`, pe server, cu modelul real. Scenariul de mai jos spune și ce nu este încă în `main`; un moment care depinde de așa ceva are rezerva lui și se arată doar dacă piesa a ajuns și a fost încercată. Momentele sunt legate de ce provoacă scenariul (valul trenului, coada de la standuri), nu de un text anume al agentului: modelul real alege singur ce propune și când, deci minutele din tabel sunt orientative. Ce s-a văzut până acum este în „Repetiția din 13 decembrie 2026”, mai jos. O seară întreagă pe „Supravegheat” cu modelul real nu a fost rulată încă, iar scorul rulării cu agent nu a fost măsurat.

### Înainte

Fără tokenuri și fără chei pe ecran. PIN-ul operatorului îl știe prezentatorul și nu se scrie nicăieri.

1. Starea serverului: `curl -s -o /dev/null -w "%{http_code}\n" https://api.andreinita.com/health` scrie `200`.
2. Panoul: `https://festflow.andreinita.com/admin` are secțiunea „Agent”, prima în bara laterală. Dacă lipsește, `AGENT_UI=1` nu este pus pe server.
3. Bara modului din „Agent” spune în ce stare e agentul. „Agent indisponibil” înseamnă că agentul nu rulează pe server: demo-ul merge pe rezerva fiecărui moment.
4. Camera de control: `https://festflow.andreinita.com/simulare`, cu PIN-ul. Nu rulează nicio seară (ceasul stă la 17:00).
5. Un iPhone cu aplicația instalată și cu notificările acceptate, pe masă, cu ecranul aprins.
6. Claude, cu serverul MCP `https://api.andreinita.com/mcp` adăugat și încercat cu o întrebare (#97).
7. Rezerva locală pornită pe laptop și lăsată să aștepte: `infra/local.sh porneste`, apoi `http://localhost:3000/admin` (`infra/README.md`, „Rezerva locală”).
8. Cu o zi înainte, pe laptop: `cd web && npm run build && npm run fum:agent` se termină cu `FUM AGENT OK`.

### În timpul demo-ului

Seara pornește cu butonul „Demo” din `/admin`: cere PIN-ul, repornește `seara-agent`, pornește ceasul și scrie jos, pe bară, ce se întâmplă la fiecare moment. Nu schimbă viteza și nu injectează nimic. Prezentatorul rămâne în secțiunea „Agent”.

| Moment | Minutul din prezentare (plan) | Ora serii, viteza | Ce apasă prezentatorul | Ce vede sala | Rezerva |
| --- | --- | --- | --- | --- | --- |
| 1. Agentul vorbește primul | 0:00–2:20 | 17:00–19:25; 240× până la 18:30, apoi 24× în fereastra trenului | „Demo”, PIN-ul. Apoi nu apasă nimic | Bara anunță trenul de la 18:40. Agentul intervine primul în flux, fără ca cineva să fi apăsat ceva: o propunere pentru Acces rapid Est, cu cifrele pe care se sprijină și cu ora lor, sau, dacă nu are oameni liberi, o întrebare către dispecer. Prezentatorul arată cardurile porților, unde se vede necesarul de la Est | Agentul nu răspunde: bara modului spune de ce, iar dispecerul lucrează singur. Prezentatorul arată cardurile porților: necesarul la Est crește înainte să existe coada |
| 2. Omul acceptă și poarta se acoperă | 2:20–3:40 | Când apare propunerea de personal pentru Acces rapid Est: în fereastra trenului sau în momentul `poarta` (19:43–20:20), 24× | „Acceptă” pe propunere, PIN-ul; „Arată pe hartă”; „Înapoi la decizie”. O propunere așteaptă cam un minut real la 24×, apoi expiră | Cardul trece pe „Aplicată”. Pe hartă, poarta e scoasă în evidență. După zece minute ale serii (25 de secunde la 24×), cardul arată înainte și după: angajații de la poartă și cei lipsă | Propunerea a expirat: prezentatorul o arată în flux, cu motivul și cifrele ei, și trece mai departe. Simulatorul refuză acțiunea: cardul spune „Refuzată” cu motivul, ceea ce arată limitele din cod. Fără agent: prezentatorul deschide „Acum” și arată coada de la Est cu dispecerul singur |
| 3. O întrebare și o notificare | 3:40–4:20 | 20:20–20:38, 72× | „Întreabă agentul”: „De ce ai trimis oameni la Acces rapid Est?”; „Acceptă” pe propunerea de notificare, dacă agentul a făcut una | Răspunsul sosește în flux, cu cifrele deciziei. Notificarea acceptată ajunge pe iPhone-ul de pe masă | Chatul răspunde „Agentul nu este disponibil”: prezentatorul deschide decizia în inspector, unde motivul și dovezile sunt scrise. Agentul nu propune nicio notificare sau ea nu ajunge: se trimite din camera de control, cu `puppet notify`, telefonului ales |
| 4. Scorul în trei moduri | 4:20–5:20 | 20:38–21:15, momentul `baruri`, 24×, apoi 72× | Opțional, înainte de 20:43: „Autonom”, confirmarea și PIN-ul. Apoi arată banda de scor | Pe „Autonom”, decizia de stand care urmează se aplică singură și cardul ei are „Anulează”. Scorul rulării de acum stă lângă cele două rulări de referință: fără dispecer și cu dispecerul singur | Banda spune „fără date”: prezentatorul arată tabelul măsurat din `simulator/README.md` (mai jos) |
| 5. Aceeași întrebare din Claude | 5:20–6:30 | 21:35 și după, 72× | În Claude: „Ce a hotărât agentul la Acces rapid Est și de ce?” | Claude răspunde prin MCP cu aceeași decizie și aceleași cifre ca panoul | MCP nu se conectează sau unealta lipsește: întrebarea de rezervă este „Câți oameni sunt la Scena centrală și cât stau în medie?”, la care MCP răspunde de dinaintea pivotului |

Rezerve care țin de tot demo-ul:

- **API-ul Claude nu răspunde.** Agentul trece singur „în pauză”, bara modului spune motivul, dispecerul merge mai departe. Se spune sălii exact asta.
- **Tunelul sau internetul cade.** Se trece pe laptop: `http://localhost:3000/admin`, aceeași seară, pornită din nou cu „Demo”. MCP nu merge în rezervă.
- **Simulatorul trebuie repornit.** „Demo” repornește seara de la 17:00; primul moment vine după 34 de secunde.
- **PIN greșit.** Fereastra spune „PIN greșit.” și așteaptă; comanda nu se pierde.

### Repetiția din 13 decembrie 2026

**Pe laptop, cu agentul pe reguli fixe.** Scenariul a fost rulat de două ori cap-coadă: panoul, backendul și simulatorul din `main`, cu `AGENT_SCRIPTED=1`, fără modelul real și fără cheia lui. Ambele rulări au pornit doar din butonul „Demo” și s-au încheiat singure, după 10 minute și 35 de secunde, fără erori în pagină și fără nicio intervenție de mână. Regulile fixe sunt puține (o întrebare când nu sunt oameni liberi, o mutare de personal, locuri de servire la standuri), deci ce a propus agentul aici nu spune ce va propune modelul real.

| Ce | Rezultat |
| --- | --- |
| Turul pornește seara și se încheie singur | Da, de două ori |
| Agentul intervine primul în fereastra trenului | Da: o întrebare, la 19:10 („lipsesc 5 angajați de poartă și niciunul nu este liber”) |
| „Acceptă” pe mutarea de personal de la Acces rapid Est (propusă la 19:45) | „Aplicată”; după zece minute cardul arată înainte și după |
| „Arată pe hartă” și „Înapoi la decizie” | Da |
| „Acceptă”, apoi „Anulează” pe o decizie de stand | „Aplicată”, apoi „Anulată” |
| „Respinge” | „Respinsă” |
| „Oprit” | Nicio decizie nouă cât a stat oprit (peste 20 de minute ale serii) |
| „Autonom” | O decizie de stand s-a aplicat singură, la 20:47 |
| Banda de scor | Rularea de acum lângă cele două repere |
| Chatul | „Agentul nu este disponibil acum”: chatul are nevoie de cheia modelului, deci pe reguli fixe nu răspunde |
| Notificarea pentru vizitatori | Nicio propunere de notificare; regulile fixe o fac doar când nu pot suplimenta un stand |
| După 21:01 | Agentul nu a mai propus nimic; momentele `zona`, `medical` și `intarziere` au dat doar „Nicio acțiune” |

**Pe server, cu modelul real.** Două lucruri, măsurate o dată fiecare:

- Chatul a răspuns la întrebarea din momentul 3 în 7,2 secunde, cu cifrele deciziei păstrate.
- Într-o seară rulată pe „Autonom” la circa 47×, agentul a luat 12 decizii. Cinci au fost aplicate prin simulator: o mutare de personal la Acces rapid Est și patru suplimentări la standuri. Șapte au fost doar notate, dintre care patru cu „situația s-a schimbat”, pentru că la viteza aceea răspunsul modelului a venit prea târziu. Scenariul rulează momentele cu decizii la 24×, viteză neîncercată încă cu modelul real. Dacă și la 24× deciziile vin prea târziu, viteza acelor momente trebuie coborâtă în scenariu (o schimbare în `simulator/`), ceea ce lungește demo-ul.

Neacoperit până acum: o seară întreagă pe „Supravegheat” cu modelul real, o notificare ajunsă pe un telefon și întrebarea din Claude prin MCP (#97).

### Ce este în `main` și ce nu

| Piesa | Starea |
| --- | --- |
| Pagina de supraveghere, chatul, personalul de la server, turul, testul de fum | În `main` |
| Tabloul operațional și coada de comenzi în simulator | În `main`; pe server pornite cu `FESTFLOW_OPERATIONS=1` |
| Agentul care hotărăște (bucla, deciziile, limitele) | În `main` (PR #386); pornește cu `AGENT_ENABLED=1` și cu cheia Claude, puse pe server. Nu a rulat încă o seară întreagă cu modelul real |
| Chatul pe partea de backend și uneltele MCP de citire ale agentului | În `main` (PR #385, PR #378) |
| Mutarea angajaților și notificarea vizitatorilor prin comandă | În `main`: simulatorul le aplică și refuză cu un motiv din contract ce nu se poate (niciun angajat liber, post blocat, loc nepotrivit). Nu au fost verificate independent |
| Zonele de apropiere | Contractul C2, zonele din hartă, potrivirea pe telefon (oprită implicit), telefoanele virtuale care trimit zona și blocul „Spre intrări” din panou sunt în `main`. Sosirile pe poartă numărate din zone (#103) nu sunt: până atunci backendul primește zona, dar nu o numără, iar blocul „Spre intrări” nu apare |
| Scorul rulării cu agent și latențele modelului | Nemăsurate |

### Cifrele măsurate

Aceeași seară, sămânța 12, rulată fără dispecer, cu dispecerul singur și cu un răspuns bun scris de mână peste dispecer. Răspunsul scris de mână este un reper pentru ce poate o comandă dată la timp, nu agentul. Tabelul întreg este în `simulator/README.md`.

| Cifra | Fără dispecer | Dispecerul singur | Răspunsul scris de mână |
| --- | ---: | ---: | ---: |
| Cea mai lungă așteptare la Acces rapid Est, momentul `tren` | 1.098 s | 177 s | 22 s |
| Cea mai lungă așteptare la Acces rapid Est, momentul `poarta` | 1.150 s | 500 s | 27 s |
| Renunțați la cele două baruri din Arena, momentul `baruri` | 362 | 389 | 11 |
| Urgența din Arena: primul medic ajunge după | pierdută | 155 s | 0 s |

### După

1. „Oprește” pe bara turului, dacă mai rulează. Seara rămâne cum e.
2. Agentul trece pe „Oprit” din bara modului, cu PIN-ul.
3. Rezerva locală se oprește cu `infra/local.sh opreste`.

### Demo-ul dinaintea pivotului

Rămâne ca rezervă, pe `seara-demo`, din camera de control:

1. Pornește seara simulată. Panoul arată valul de sosiri din ETA înainte ca telefoanele să ajungă la porți.
2. La intrare, senzorul real numără când trece cineva prin fața lui; senzorii virtuali acoperă restul porților.
3. Muți un telefon marionetă dintr-o zonă în alta și timpul petrecut se schimbă pe loc.
4. Tragi pe hartă cele două iPhone-uri reale, unul cu bilet și unul doar pe promenadă. Panoul arată sosirea fiecăruia în zonă, iar telefoanele își schimbă statisticile pe ecran.
5. Tai rețeaua telefoanelor virtuale. Când revine, panoul se completează retroactiv din cozile offline.
6. Întrebi Claude, prin MCP, câți oameni sunt la Scena centrală și cât stau în medie. Răspunsul are aceeași cifră ca panoul.

Panourile marchează vizibil datele ca simulate, ca nimeni din echipa Nibiru să nu le ia drept cifre reale ale complexului.

## Butonul „Demo”: turul care merge singur

Butonul are două tururi. Cu secțiunea „Agent” pornită (`AGENT_UI=1`), pe `/admin`, rulează turul serii agentului: repornește `seara-agent`, pornește ceasul fără să aleagă o viteză și doar povestește seara. Textul de pe bară se schimbă cu două minute ale serii înaintea fiecărui moment, după orele date de simulator (`hello.moments`); turul nu trimite nicio viteză și niciun eveniment, la sfârșitul ultimului moment oprește ceasul, ca scorul să rămână pe ecran, iar „Oprește” nu atinge ceasul. Textele sunt în `web/src/lib/demo-agent.ts`. Fără flag și pe celelalte pagini rulează turul de mai jos, pe `seara-demo`, neschimbat.

În antetul celor trei vederi (Urmărire, Admin, Angajat) este un buton „Demo”. Apăsat, rulează singur un tur al serii pe simularea reală, cât vorbesc prezentatorii: trimite simulatorului aceleași comenzi ca fila Control, cu PIN-ul operatorului. Turul ține cam două minute și jumătate.

| Pas | Ce vede sala | Ce se trimite | Cât ține |
| --- | --- | --- | --- |
| 1 | O seară nouă, derulată până vin primii oameni | `restart` cu `seara-demo`, dispecerul pornit, viteza 600× | până la 18:30, ora serii |
| 2 | Lumea intră și se împarte pe zone | viteza 30× | 9 s |
| 3 | Un val de 1.200 de oameni la Acces rapid Vest | `wave` la `poarta-vest`, întins pe 3 minute | 8 s |
| 4 | Accesul Vest se închide, coada pleacă spre Est | `gate` cu `open: false` | 12 s |
| 5 | Accesul Vest se redeschide | `gate` cu `open: true` | 7 s |
| 6 | Urgență medicală în Nibiru Arena, dispecerul trimite medicii | `challenge` `medical`, gravitate 2 | până e rezolvată, cel mult 28 s |
| 7 | Cade rețeaua: telefoanele tac, cifrele rămân | `incident` `network_outage` | 10 s |
| 8 | Rețeaua revine, cifrele ajung din urmă | `incident` `clear` | 8 s |
| 9 | Derulare spre headliner: Arena se umple, prognoza urcă | viteza 600× | până la 23:45, ora serii |
| 10 | Seara merge mai departe, în ritm calm | viteza 10× | 6 s |

Cum se poartă:

- Pașii, textele și duratele sunt date, în `web/src/lib/demo.ts`; se schimbă doar acolo. Cel care îi rulează (`web/src/lib/demo-tur.ts`) stă în afara paginilor, deci trecerea între vederi nu oprește turul.
- Cât rulează, o bară fixă jos arată pasul, textul lui, ora serii și cât a trecut din pas, cu butoanele „Pauză / Continuă”, „Pasul următor” și „Oprește”. „Pauză” oprește și ceasul serii. „Oprește” lasă seara cum e în clipa aceea, la 10×.
- Înainte să pornească, bara avertizează că turul repornește seara pentru toți cei care o urmăresc. Un al doilea clic pe „Demo” cât turul rulează nu face nimic.
- Scenariul își schimbă singur viteza la anumite ore (20:00, 20:30 și celelalte); turul o pune la loc pe cea a pasului.
- O comandă refuzată se vede în bară, iar turul stă în pauză: la PIN greșit cere PIN-ul, iar dacă simulatorul tace arată „Simulatorul nu răspunde.” „Continuă” reia de la comanda rămasă.
- Două tururi pornite din două browsere: cel de-al doilea repornește seara, iar primul vede că rularea nu mai e a lui și se oprește fără să mai trimită nimic. Al doilea nu este avertizat că un tur rula deja, pentru că starea simulatorului nu spune asta.
- Fără backend, cifrele venite de la API rămân goale; turul are nevoie doar de simulator.
