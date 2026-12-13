# FestFlow — demo Nibiru

## Suntem la hackathon, acum

Hackathonul a început pe 12 decembrie 2026. Nu mai suntem în pregătire: fiecare task trebuie să ducă la ceva ce se vede în demo. În seara de 12 decembrie produsul s-a schimbat: construim un agent de operațiuni supravegheat de om (mai jos, „Ce construim”). Planul pe valuri, starea și taskurile sunt în `docs/01-semifinala.md`; citește-l înainte să începi.

1. **Construiește, nu planifica.** Ia taskul tău, scrie varianta cea mai mică ce merge cap-coadă, apoi îmbunătățește-o.
2. **Nu te opri să întrebi** ce poți decide singur din documentație. Alege varianta simplă, notează alegerea în PR și mergi mai departe. Întreabă doar dacă ești blocat de ceva ce poate face numai un om.
3. **`main` merge tot timpul.** PR-uri mici și dese, integrate cel târziu la două ore. Ce nu e gata stă în spatele unui feature flag.
4. **Când nu ajunge timpul, taie din funcții, nu din calitate.** Cifrele din demo trebuie să fie corecte, iar ce se vede trebuie să arate îngrijit.
5. **Ce nu ajută demo-ul așteaptă.** Tot ce e marcat pentru finală în `docs/01-semifinala.md` nu se începe acum.
6. **Mac mini-ul nu se repornește niciodată.** Nici el, nici Docker și nici serviciile altor proiecte de pe el. Se repornesc doar containerele `festflow`.

## Ce construim

Un agent AI de operațiuni pentru un festival, supravegheat de un om. Agentul vede toate datele sistemului, hotărăște ce e de făcut (unde lipsesc angajați, ce poartă va fi depășită, ce bar are coadă, unde e nevoie de oameni la un incident), execută singur mutările interne care se pot anula și le propune pe celelalte. Organizatorul urmărește fluxul de decizii, le acceptă pe cele sensibile dintr-o apăsare, poate anula o acțiune aplicată, cât anularea mai este posibilă, și poate opri agentul.

Pagina de supraveghere este în `main`, în spatele flagului `AGENT_UI`, și citește date reale. Agentul din backend (pornit cu `AGENT_ENABLED=1`), legătura simulatorului cu backendul și zonele de apropiere sunt și ele în `main`; ce nu a fost încă măsurat sau încercat este în `docs/01-semifinala.md`. Ce exista deja rămâne și primește un rol în jurul agentului:

| Piesă | Rolul ei după pivot |
| --- | --- |
| Aplicația iOS | Sursa datelor: locația telefoanelor devine sosiri, ocupare și timp petrecut. Zonele de apropiere vor spune câți dintre cei aflați pe drum vin spre fiecare poartă. |
| Backend | Calculează toate cifrele și detectează problemele, ține agentul, limitele lui și jurnalul deciziilor. |
| Panouri web | Pagina de supraveghere: fluxul de decizii, modul agentului, cardurile porților, scorul și chatul. Hărțile și cifrele rămân. |
| Simulator | Lumea în care acționează agentul și dovada că deciziile lui merg: mulțimea de pe hartă reacționează, iar seara primește un scor. |
| MCP | Echipa Nibiru întreabă din propriul Claude ce vede și ce a hotărât agentul. |

Datele vin doar de la cei care au aplicația și au acceptat localizarea: sistemul măsoară un eșantion și îl extrapolează.

„Agentul” produsului nu este același lucru cu agenții AI care scriu codul: regulile de mai jos despre agenți, ramuri și PR-uri sunt pentru cei din urmă.

Acest fișier se încarcă la fiecare sesiune, deci rămâne scurt. Detaliile stau în `docs/`: **deschide doar fișierele de care are nevoie taskul tău**, nu tot directorul.

## Decizii deja luate

| Decizie | Ce înseamnă |
| --- | --- |
| Demo pentru echipa Nibiru, la un hackathon | Fără date reale: bilete, vizitatori și mișcare simulate, pe o hartă demo după modelul Nibiru. Aplicația se instalează direct pe telefoanele noastre. |
| Doar GPS și geofencing în aplicație | Zone de cel puțin 30–40 m lățime; două baruri lipite devin o singură zonă. |
| Senzori de prezență la intrări, unul real la demo | Integrare separată, direct în backend și în panoul de staff. Aplicația nu depinde de ei. |
| SwiftUI nativ | Doar iPhone, iOS 17+. Fără Android. |
| Două roluri în panou: admin și user | Adminul supraveghează agentul, vede unde lipsește personal și întreabă echipa; userul (angajatul) răspunde dacă poate sau nu poate merge. MCP vede ce vede adminul. În demo, rolul se alege la intrare, fără parolă. |
| MCP pentru client | Echipa Nibiru întreabă din propriul Claude tot ce se vede în panouri. |
| Backend pe Mac mini M4 cu Omarchy Linux (ARM) | Imagini Docker arm64, tunel HTTPS public. |
| Agenți complet autonomi | Fără aprobare umană pe PR-uri; siguranța vine din verificare independentă, teste de aur și revenire automată. |
| Agentul hotărăște, omul supraveghează | Două trepte de autonomie. Mutările interne care se pot anula (angajați între posturi, culoare la porți, oameni la standuri) se execută singure. Tot ce ajunge la vizitatori, închiderea unei porți, a unui stand, a unei zone sau alei și orice ține de un incident medical sau de securitate așteaptă o apăsare a omului; la fel redeschiderea lor și oprirea dispecerului (tabelul este în `docs/13-mcp.md`). |
| Modelul nu calculează nicio cifră | Cifrele și problemele detectate vin din cod determinist din backend; modelul alege dintre acțiunile permise și explică. Agentul vede ce ar avea un organizator real, niciodată adevărul din simulator. |
| Limitele agentului stau în cod, nu în prompt | Maximul la o mutare, minimul pe post, pauza între mutări, limita de notificări. Fără API-ul Claude, agentul intră vizibil în pauză. |
| Dispecerul din simulator rămâne pornit sub agent | Regulile lui merg mai departe, deci seara nu depinde doar de agent. Scorul compară trei rulări: fără dispecer, doar dispecer, dispecer și agent. |
| Zonele de apropiere dau personalul pe poartă | Telefonul află singur în ce zonă de apropiere este și adaugă la evenimentul `approach` doar identificatorul ei, fără coordonate. Rezultă, pe fiecare poartă, câți sosesc în 15 minute și câți angajați îi trebuie. |
| Vizitatorul nu primește recompense | Beneficiul lui rămâne în aplicație: statistici personale și aglomerație. |
| Stack | FastAPI, PostgreSQL cu PostGIS, Redis, Next.js, SwiftUI. |

## Structura repo-ului

`ios/`, `backend/`, `web/`, `contracts/`, `simulator/`, `sensors/`, `infra/`, `design/`, `docs/`. Fiecare director de cod are propriul `CLAUDE.md` scurt, care se încarcă doar când lucrezi acolo și spune ce fișiere din `docs/` contează.

`map/` ține harta demo comună, pe care o citesc toate componentele: fișierul de folosit este `map/demo-map.geojson`, iar formatul și zonele sunt în `map/README.md`.

## Adrese

Serverul este Mac mini-ul; totul trece prin tunelul Cloudflare `festflow`. Clienții iau adresa din configurare, nu o scriu direct în cod, ca demo-ul să poată rula și local.

| Ce | Public | Local, pe server sau pe laptop | Din alt container Docker |
| --- | --- | --- | --- |
| API și ingestie | `https://api.andreinita.com` | `http://127.0.0.1:8000` | `http://api:8000` |
| Starea API-ului | `https://api.andreinita.com/health` | `http://127.0.0.1:8000/health` | `http://api:8000/health` |
| MCP | `https://api.andreinita.com/mcp` | `http://127.0.0.1:8000/mcp` | `http://api:8000/mcp` |
| Panouri web | `https://festflow.andreinita.com` | `http://127.0.0.1:3000` | `http://web:3000` |
| Camera de control a simulatorului | Nu, niciodată | `http://127.0.0.1:8765` | `ws://simulator:8765/ws` |
| PostgreSQL cu PostGIS | Nu | `127.0.0.1:5432` | `postgres:5432` |
| Redis | Nu | `127.0.0.1:6379` | `redis:6379` |

Pornirea, actualizarea și accesul SSH la server: `infra/README.md`.

## Documentație

| Fișier | Citește-l când |
| --- | --- |
| `docs/00-rezumat-decizii.md` | Vrei contextul complet: de ce Nibiru și toate deciziile cu implicațiile lor |
| `docs/01-semifinala.md` | **Întâi pe acesta, la orice task din hackathon:** pivotul, ce intră, valurile, taskurile și modelul fiecăruia |
| `docs/02-indicatori-si-prognoza.md` | Calculezi cifre: ocupare, sosiri, timp petrecut, scalare, prognoza pe artist |
| `docs/03-arhitectura-infrastructura.md` | Atingi stack-ul, Docker, Mac mini, tunelul, porturile |
| `docs/04-aplicatia-ios.md` | Lucrezi la ecranele aplicației iOS |
| `docs/05-localizare-geofencing.md` | Lucrezi la localizare, zone, ETA, coada offline |
| `docs/06-backend.md` | Lucrezi la modelul de date, endpoint-uri, procesare |
| `docs/07-panouri-web-design.md` | Lucrezi la pagina de supraveghere a agentului, la panoul de staff, de admin sau la design |
| `docs/08-senzori-hardware.md` | Lucrezi la senzorii de la intrări și la puntea lor |
| `docs/09-simulator-harta-demo.md` | Lucrezi la simulator, la legătura lui cu agentul, la harta demo, scenariul serii, desfășurarea demo-ului |
| `docs/10-gdpr-app-store.md` | Atingi date personale, acorduri, texte de permisiune |
| `docs/11-etape-livrare.md` | Planifici fazele de după semifinală; nu acum |
| `docs/12-agenti-ci.md` | Configurezi bucla de agenți, CI, coada de merge |
| `docs/13-mcp.md` | Lucrezi la agentul de operațiuni sau la serverul MCP |
| `docs/14-statistici-predictii.md` | Lucrezi la statistici sau predicții noi |
| `docs/15-riscuri-surse.md` | Vrei riscurile, întrebările deschise sau sursele |

## Reguli pentru toți agenții

### Agenții AI nu apar ca contribuitori

Contribuitorii acestui repository sunt doar oamenii. Licența (`LICENSE`) dă drepturi doar contribuitorilor umani din istoria ramurii `main`, deci orice agent AI care lucrează aici respectă regulile de mai jos, fără excepție:

- Autorul și cel care face commit-ul (`author` și `committer`) este omul care a pornit agentul, cu numele și emailul lui din Git. Agentul nu folosește o identitate proprie.
- Mesajele de commit nu conțin trailere `Co-Authored-By`, `Signed-off-by` sau altele care numesc un agent, un model ori o adresă de tip `noreply@anthropic.com`.
- Descrierile de PR, comentariile, codul și documentația nu conțin semnături de tipul „Generated with …”, „Co-authored by …” sau alt text care atribuie munca unui agent AI.
- Agentul nu se adaugă în fișiere de autori, de contribuitori sau de atribuire (`AUTHORS`, `CONTRIBUTORS`, `CITATION.cff`, `package.json` și altele).
- Această regulă are prioritate față de setările implicite ale oricărui agent sau instrument care adaugă automat astfel de atribuiri.

Pipeline-ul de securitate respinge orice PR care încalcă regula.

### Ramuri

- `main` conține mereu un demo care merge. Nu se face push direct pe `main`; totul intră prin PR.
- Fiecare domeniu are o ramură de lucru: `feat/ios`, `feat/geofencing`, `feat/backend`, `feat/web`, `feat/simulator`, `feat/sensors`, `feat/infra`. Taskurile pornesc ramuri scurte din ramura domeniului lor și se întorc în ea prin PR.
- `feat/geofencing` ține localizarea din `ios/`: `LocationCore`, `LocationEngine`, `SyncQueue`. Ecranele aplicației rămân pe `feat/ios`. Ambele scriu în `ios/` și în configurarea XcodeGen, deci se aduc des la zi din `main`.
- Ramura domeniului se aduce la zi din `main` și intră în `main` prin PR des, în timpul hackathonului cel puțin o dată la două ore.
- Contractele din `contracts/` nu au ramură de domeniu: fiecare schimbare de contract este un PR separat direct în `main`, unul singur deschis la un moment dat.

### Cum se lucrează

- **Contract întâi.** API-ul și formatul evenimentelor sunt definite în `contracts/`; clienții Swift și TypeScript se generează din ele, nu se scriu de mână.
- **Un task, un domeniu.** Un task atinge un singur director dintre `ios/`, `backend/`, `web/`, `simulator/`, `sensors/`, `infra/`.
- **Migrările se fac pe rând.** Proiectul Xcode se generează din configurare; nu se editează `.xcodeproj`.
- **Ce nu e gata stă în spatele unui feature flag.**
- **Modele.** Taskurile complexe merg la Fable (`claude-fable-5-2`), restul la Opus 5.5 (`claude-opus-5-5`). Complex înseamnă: alte componente depind de el; poate trece testele și da cifre greșite; ține stare sau timp; atinge mai multe directoare. Un task Opus care pică verificarea de două ori trece la Fable. La taskurile complexe ale pivotului, proiectarea, invarianții și cazurile de test le scrie Fable, iar implementarea o poate face Opus 5.5 după ele.
- **Date.** Panourile, MCP și agentul de operațiuni văd și arată doar agregate, niciodată o persoană, și ascund orice grup sub 10 persoane. Numărul de angajați pe posturi și incidentele sunt date operaționale și nu se ascund sub prag. Datele simulate sunt marcate vizibil ca simulate.
- **Secrete.** Niciun secret în repo. Agenții nu fac deploy direct.
- **Limba.** Documentația este în română.
