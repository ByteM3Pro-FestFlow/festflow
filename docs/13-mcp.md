# Agentul de operațiuni și suportul MCP

Acest fișier descrie două lucruri legate: agentul de operațiuni, care rulează în backend și hotărăște, și serverul MCP, prin care echipa Nibiru întreabă din propriul Claude. Amândouă stau peste același strat de servicii, deci văd aceleași cifre ca panourile.

## Agentul de operațiuni

Agentul a apărut după pivotul din 12 decembrie 2026 (`docs/00-rezumat-decizii.md`). Contractul C1 și codul agentului din backend sunt în `main` (starea pe PR-uri este în `docs/01-semifinala.md`); sursa rămâne codul, iar acest fișier explică regulile lui.

### Ce face și ce nu face

- **Vede** ce ar avea sistemul unui organizator real: agregatele din aplicație, senzorii, prognoza, datele de apropiere și datele operaționale (angajați pe posturi, incidente, culoare la porți, cozi la standuri). Nu citește niciodată adevărul din simulator.
- **Nu calculează nicio cifră.** Codul din backend produce fiecare număr și fiecare problemă detectată. Modelul ordonează problemele, alege dintre acțiunile permise și explică în română de ce.
- **Anticipează** cu 15–30 de minute. Dispecerul din simulator reacționează când coada s-a format; agentul mută oameni înainte.
- **Nu înlocuiește dispecerul.** Regulile rulează mai departe sub el.

### Ce primește agentul la fiecare apel

Un context compact, de câțiva kiloocteți, construit de cod din aceleași servicii pe care le folosesc panourile și MCP: ora serii, ce cântă și ce urmează, personalul pe fiecare poartă, încărcarea zonelor, incidentele deschise, cele mai lungi cozi la standuri, prognoza pe ora următoare, angajații pe posturi și roluri, regulile permanente active și ultimele decizii cu rezultatele lor. Fiecare cifră își poartă momentul la care a fost calculată. În context nu intră niciodată evenimente brute, nimic pe dispozitiv și niciun grup de vizitatori sub 10.

Agentul este trezit de trei lucruri: o problemă nouă sau agravată din detectorul de situații, un incident nou și un semnal la fiecare zece minute ale serii. O situație produce o singură decizie, iar apelurile la model nu se suprapun.

Detectorul de situații (`situation`) este cod, nu model. Urmărește: o zonă la 80% și la 100% din capacitate, o coadă la stand peste prag, lipsa de personal la o poartă, un incident cu prea puțini oameni sau aproape de termen, un vârf din prognoză în următoarele 20 de minute și date învechite. Gravitatea este o formulă documentată, între 0 și 1. Pragurile exacte se scriu aici când intră taskul A4.

### Acțiunile și cele două trepte de autonomie

Modelul răspunde doar prin apeluri de unelte: câte una pentru fiecare fel de acțiune, plus „nicio acțiune”, cu motiv, și „întreabă omul”, cu o întrebare.

| Acțiune | Treaptă | Cum se anulează |
| --- | --- | --- |
| Mută un număr de angajați cu un rol la o poartă, o zonă, o alee sau un incident | Automată; spre un incident medical sau de securitate, cere acceptul omului | Eliberând angajații acelei mutări |
| Eliberează angajații unei mutări | Automată | Nu are |
| Schimbă culoarele de bază ale unei porți | Automată | Punând la loc numărul dinainte |
| Schimbă câți oameni servesc deodată la un stand | Automată | Punând la loc numărul dinainte |
| Închide sau deschide o poartă, un stand, o zonă sau o alee | Cere acceptul omului | Aceeași comandă, cu starea dinainte |
| Trimite o notificare celor cu aplicația dintr-un loc, cu o alternativă | Cere acceptul omului | Nu se poate anula |
| Pornește sau oprește dispecerul din simulator | Cere acceptul omului | Aceeași comandă, cu starea dinainte |

Tabelul este cel din contractul C1 (`contracts/README.md`, „Operațiuni și agent”). Pivotul cere acceptul doar pentru închidere; contractul îl cere și pentru redeschidere, ceea ce este mai strict. Treapta o hotărăște codul, după felul acțiunii, nu modelul. Semnalarea unei zone, luată în calcul la început, a fost scoasă.

Modul agentului schimbă treapta pentru toate:

| Mod | Ce înseamnă |
| --- | --- |
| Oprit | Niciun apel la model, nicio decizie. Dispecerul lucrează singur. Așa oprește omul agentul. |
| Supravegheat | Fiecare acțiune așteaptă o apăsare. |
| Autonom | Cele două trepte de mai sus. |

Separat de mod, agentul are o stare: oprit, activ sau în pauză. „În pauză” înseamnă că ar trebui să meargă, dar s-a oprit singur (modelul nu răspunde, tabloul operațional lipsește); reîncearcă la următorul declanșator.

O propunere pe care nu o acceptă nimeni expiră la o oră a serii scrisă pe ea (`expires_at`). Poate fi acceptată cel puțin 10 minute ale serii și cel puțin 60 de secunde reale, ca la viteze mari ale simulatorului omul să apuce să apese. Propunerile unei rulări vechi a simulatorului expiră la primul tablou operațional al unei rulări noi. Fiecare acțiune are o comandă pe care simulatorul o poate executa (`docs/09-simulator-harta-demo.md`).

### Limitele din cod

Limitele nu stau în prompt. Fiecare acțiune propusă trece printr-un modul fără model, care răspunde: permisă, cere accept sau refuzată, cu motivul.

| Limită | Valoarea implicită |
| --- | --- |
| Angajați la o singură mutare | Cel mult 4 |
| Oameni rămași la postul din care se pleacă | Cel puțin 1 cu acel rol; pentru personalul de poartă, la o poartă deschisă, cel puțin minimul dispecerului |
| Interval minim între două schimbări ale agentului în același loc | 300 de secunde ale serii |
| Notificări către vizitatori | Una pe țintă la 15 minute ale serii și cel mult 6 pe oră a serii |
| Culoarele de bază ale unei porți | Cel mult cu 2 peste valoarea de dinaintea primei schimbări a agentului (refuzul `max_gate_lanes`) |

Valorile sunt cele specificate pentru taskul A6, care este în `main` (PR #386); fiecare este o setare a backendului, iar sursa rămâne codul lui. Limitele refuză singure și o acțiune spre un loc necunoscut sau fără oameni liberi, când tabloul operațional o arată deja. Anularea cerută de om nu trece prin limite: ultimul cuvânt îl are simulatorul. O acțiune refuzată se întoarce la model ca eroare, ca să poată alege altceva, cu un număr maxim de încercări. Nicio cale nu execută o acțiune pe care modulul nu a aprobat-o.

Dacă ceasul serii a înaintat prea mult cât a gândit modelul, decizia se verifică din nou pe cifrele proaspete înainte de execuție. Dacă API-ul Claude nu răspunde, agentul notează eroarea, apare ca fiind în pauză și încearcă din nou la următorul declanșator; dispecerul merge mai departe.

### Jurnalul deciziilor

Fiecare decizie se păstrează întreagă, ca omul să o poată înțelege și verifica:

| Câmp | Ce conține |
| --- | --- |
| Momentul | Ora serii și ora reală la care a fost luată |
| Declanșatorul | Ce a trezit agentul |
| Rezumatul și motivul | O propoziție cu ce s-a hotărât și un text scurt cu de ce, în română |
| Dovezile | Cifrele pe care s-a sprijinit: indicatorul, valoarea, serviciul care a produs-o și momentul ei |
| Acțiunile | Felul, parametrii, treapta de autonomie și starea: propusă, în execuție, aplicată, în curs de anulare, anulată, refuzată, eșuată, respinsă sau expirată |
| Rezultatul | Aceleași cifre măsurate din nou după zece minute ale serii: înainte și după |
| Modelul | Identificatorul modelului care a răspuns |
| `simulated` | Dacă cifrele vin din simulator |

Omul acceptă, respinge sau anulează o decizie întreagă din pagina de supraveghere (`docs/07-panouri-web-design.md`); un buton apăsat de două ori nu trimite două comenzi. Anularea trimite comanda inversă. Backendul spune, pe fiecare acțiune, dacă și până când se mai poate anula (`undoable`, `undo_until`):

- O acțiune aplicată se poate anula 30 de minute ale serii și cel puțin 120 de secunde reale. La acel moment backendul eliberează singur angajații mutați, în orice mod al agentului, deci nicio mutare nu rămâne fără capăt. Cei trimiși la un incident rămân până se încheie incidentul.
- O acțiune nu se mai poate anula după ce alta, mai nouă, a schimbat aceeași valoare: culoarele aceleiași porți, starea aceluiași stand, a aceleiași zone sau alei, dispecerul. Dacă cea nouă este anulată, cea veche se poate anula din nou. O mutare de angajați nu este înlocuită niciodată de alta.
- Cele trei apeluri răspund la fel dacă sunt repetate; când cererea nu mai este posibilă, răspunsul este 409.

O decizie se schimbă după ce apare, iar numărul ei de revizie (`revision`) crește la fiecare schimbare. Panoul citește întâi lista, apoi primește pe fluxul live decizia întreagă la fiecare schimbare; după o întrerupere cere doar ce s-a schimbat de la ultima revizie văzută. Golirea serii (`POST /v1/simulation/reset`) șterge, pe lângă evenimentele de locație, citirile senzorilor și telefoanele virtuale, și tabloul operațional, comenzile, deciziile și problemele; rămân modul agentului și regulile permanente. După o repornire a serii fără golire, deciziile rulării dinainte rămân ale ei: comenzile unei rulări nu se aplică în alta.

### Chatul

Chatul este pentru două lucruri: omul întreabă agentul de ce a făcut ceva și îi dă reguli permanente în cuvintele lui.

- **Poate:** să citească aceleași cifre ca uneltele MCP de citire, fără scorul simulatorului, și deciziile păstrate, deci răspunde la „de ce ai mutat oameni la Vest?” din dovezile deciziei.
- **Nu poate:** să execute o acțiune. Tot ce se execută trece prin bucla agentului și prin limite.
- **Reguli permanente:** un mesaj de felul „nu lăsa niciodată punctul medical sub doi oameni” este propus înapoi ca regulă, iar omul o confirmă. Nu se aplică în tăcere. Regulile active se văd în pagina de supraveghere și se pot șterge.

### Configurare

Backendul ține el însuși bucla, peste API-ul Claude, pentru că acțiunile trebuie să poată aștepta acceptul omului. Modelul este `claude-opus-5-5`, fixat în codul agentului, nu într-o setare; identificatorul lui se păstrează pe fiecare decizie. Testele folosesc un model înregistrat și nu ating rețeaua.

| Variabilă | Unde | Ce face |
| --- | --- | --- |
| `AGENT_ENABLED` | Backend | Comutatorul agentului. Oprit implicit; `1` îl pornește. Cu el oprit nu se face niciun apel la model și toate endpoint-urile existente se poartă ca înainte |
| `ANTHROPIC_API_KEY` | Backend | Cheia API-ului Claude, citită din mediu. Nu se scrie nicăieri în repo |
| `AGENT_EFFORT`, `AGENT_FALLBACKS`, `AGENT_TIMEOUT_SECONDS` | Backend | Opționale, cu valori implicite: `low`, pornit și 60 de secunde |
| `AGENT_UI` | Serverul panoului web | `1` arată secțiunea „Agent” din `/admin`; altfel panoul arată ca înainte |
| `CONTROL_PIN` | Serverul panoului web | PIN-ul operatorului. Panoul îl cere la fiecare comandă către agent (acceptă, respinge, anulează, modul, ștergerea unei reguli); citirea nu îl cere. Fără el, comenzile trec. 10 cifre sau mai multe |
| `FESTFLOW_OPERATIONS` | Simulator | `1` trimite tabloul operațional la backend și aplică comenzile din coada lui. Fără el, agentul nu are ce citi și comenzile lui nu ajung în seară |

Agentul are nevoie și de `AGENT_ENABLED=1`, și de cheie. Codul agentului, cu modelul fixat și cu citirea acestor variabile, este în `main` (PR #386), iar `AGENT_UI` este citit de panoul din `main`. Cât de des cheamă agentul modelul se reglează cu `AGENT_HEARTBEAT_SECONDS` și `AGENT_MIN_GAP_SECONDS`, în secunde ale serii; la o viteză mare a serii răspunsul modelului sosește cu multe minute ale serii întârziere, deci un demo cu agentul se rulează la viteze mici.

### Endpoint-urile din contractul C1

Contractul C1 este în `main`; sursa rămâne `contracts/openapi.yaml`, iar regulile lui sunt în `contracts/README.md`, „Operațiuni și agent”. Backendul le implementează pe rând (taskurile A din `docs/01-semifinala.md`); în `main` răspund toate rândurile de mai jos: tabloul operațional, coada de comenzi a simulatorului, necesarul pe porți, situația, deciziile, modul, regulile și chatul, împreună cu mesajul live `operations_updated`.

| Endpoint | La ce folosește |
| --- | --- |
| `PUT /v1/simulation/operations` | Simulatorul trimite tabloul operațional întreg |
| `GET /v1/simulation/commands`, `POST /v1/simulation/commands/{command_id}/result` | Simulatorul își ia comenzile și raportează ce a aplicat sau a refuzat |
| `GET /v1/events/{event_id}/operations` | Tabloul operațional, cu vechimea lui |
| `GET /v1/events/{event_id}/gate-staffing` | Personalul necesar pe fiecare poartă publică |
| `GET /v1/events/{event_id}/situation` | Problemele găsite de detector |
| `GET /v1/events/{event_id}/agent/decisions`, `.../decisions/{decision_id}` | Deciziile, întregi; lista se poate cere și de la o revizie încoace (`after_revision`) |
| `POST .../decisions/{decision_id}/accept`, `/reject`, `/undo` | Omul acceptă, respinge sau anulează |
| `GET` și `PUT /v1/events/{event_id}/agent/mode` | Modul și starea agentului |
| `GET` și `POST /v1/events/{event_id}/agent/policies`, `DELETE .../policies/{policy_id}` | Regulile permanente |
| `POST /v1/events/{event_id}/agent/chat` | Chatul, cu răspunsul în flux |

Fluxul live existent (`/v1/events/{event_id}/live`) primește trei mesaje noi: `operations_updated` când a sosit un tablou operațional nou sau s-a schimbat ceva calculat din el, cel mult o dată pe secundă, iar panoul recitește prin REST; `decision` cu decizia întreagă la fiecare schimbare a ei; `agent` când se schimbă modul sau starea agentului. La conectare nu se trimite nicio decizie. După golirea serii, `operations_updated` vine cu subiectul `decisions`, iar panoul citește lista din nou. Backendul aflat în lucru îl trimite și când tabloul trece din proaspăt în vechi; contractul nu o cere. Un tablou operațional este proaspăt 60 de secunde reale; după aceea `status` devine `no_data`, cu ultimele cifre, și nu se citește ca zero.

## Serverul MCP

Serverul MCP este pentru client: echipa Nibiru își conectează propriul Claude și întreabă în limbaj natural ce se vede în panou, inclusiv ce a hotărât agentul și de ce. Fiecare unealtă întoarce exact JSON-ul rutei REST pe care o citește panoul, deci cifra din Claude este cifra din panou. Uneltele sunt definite în contract: `contracts/mcp/tools.src.yaml` este sursa, `contracts/mcp/tools.json` este generat din ea, iar tabelul unealtă, rută și schemă este în `contracts/README.md`, „Unelte MCP”. Dacă acest fișier și contractul nu se potrivesc, contractul are dreptate.

### Adresa și tokenul

- **Adresa publică:** `https://api.andreinita.com/mcp`, exact așa, fără `/` la final; trece prin același tunel ca restul API-ului. Local: `http://127.0.0.1:8000/mcp`.
- **Tokenul:** unul singur și fix, `MCP_TOKEN`, trimis de Claude în antetul `Authorization: Bearer <token>`. Pe server stă în `~/festflow/infra/.env`, de unde îl ia `infra/compose.yaml`; același token apără și tot `/v1` (`contracts/README.md`, „Acces”). Valoarea nu se scrie în repo și nu se pune niciodată în adresă, fiindcă adresele ajung în loguri.
- **Fără token:** fără `MCP_TOKEN`, `/mcp` nu există, iar restul API-ului pornește normal. Doar local, cu `FESTFLOW_ENV=local`, MCP merge și fără token, și atunci răspunde doar la adresele locale. Nu există OAuth.
- **Transportul:** Streamable HTTP, fără stare, cu răspunsuri JSON; abonările la schimbări sunt oprite.

### Uneltele

Paisprezece unelte, toate de citire, scrise în `backend/festflow/mcp_server.py` peste aceleași servicii ca rutele REST. `event_id` este opțional la toate: fără el, unealta folosește evenimentul demo, primul din `GET /v1/events`. Răspunsul vine ca `structuredContent`. Uneltele care primesc `evening` aleg seara la fel ca panoul („Seara implicită” în `contracts/README.md`); fără `evening`, seara este cea de pe ceasul evenimentului.

**Vizitatori și prognoză**

| Unealtă | La ce răspunde | Același JSON ca |
| --- | --- | --- |
| `get_live_occupancy` | Câți oameni sunt acum în incintă și în fiecare zonă, cu bilet și pe promenadă, și câți au plecat în ultima oră; `zone_id` restrânge la o zonă | `GET /v1/events/{event_id}/occupancy` |
| `get_dwell_stats` | Cât se stă în fiecare zonă într-o seară: durata medie și mediană a vizitelor și numărul lor; argumente `evening`, `zone_id`, `audience` | `GET /v1/events/{event_id}/dwell` |
| `get_visitor_split` | Câți dintre cei din incintă au bilet și câți sunt doar pe promenadă, acum și pe intervale de 15 minute; argument `evening` | `GET /v1/events/{event_id}/visitor-split` |
| `get_arrival_forecast` | Câți oameni cu bilet ajung la porți în următoarele 15, 30 și 60 de minute și curba sosirilor pe seară: prezisă din preferințe, corectată cu ETA, măsurată; argument `evening` | `GET /v1/events/{event_id}/arrivals` |
| `get_artist_forecast` | Orele de vârf ale serii și câte un card pe artist: câți l-au ales, câți sunt înăuntru, câți ajung la timp, câți întârzie, câți nu au plecat, audiența estimată la start; argumente `evening`, `artist_id` | `GET /v1/events/{event_id}/forecast` |

**Calitatea datelor și punctele de interes**

| Unealtă | La ce răspunde | Același JSON ca |
| --- | --- | --- |
| `get_data_quality` | Cât de proaspete sunt datele, cât de mare este eșantionul de telefoane, factorul de scalare pe tip de public, pragul de ascundere, starea fiecărui senzor (`ok` sau `no_data`) și dacă datele sunt simulate | `GET /v1/events/{event_id}/data-quality` |
| `get_pois` | Unde sunt standurile, toaletele, barurile, activările partenerilor și serviciile: nume, categorie, poziție și zona fiecăruia; fără cifre; argumente `category`, `zone_id` | `GET /v1/events/{event_id}/pois` |

**Operațiuni și agent**

| Unealtă | La ce răspunde | Același JSON ca |
| --- | --- | --- |
| `get_operations` | Tabloul operațional: angajații pe posturi și pe roluri, doar ca numere, cât lipsește fiecărui loc, porțile cu culoarele, coada și așteptarea lor, incidentele deschise, standurile, rezerva de personal și scorul simulatorului; cu `status: no_data`, cifrele sunt ultimele cunoscute, nu cele de acum | `GET /v1/events/{event_id}/operations` |
| `get_gate_staffing` | Pe fiecare intrare în complex pentru public: câți oameni ajung în următoarele 15 minute, câte culoare și câți angajați trebuie, câți sunt și diferența (`gap`); `arrivals_source` spune dacă sosirile vin din zonele de apropiere | `GET /v1/events/{event_id}/gate-staffing` |
| `get_situation` | Problemele văzute acum de detector, cele mai grave primele: felul, locul, gravitatea între 0 și 1 și cifrele din spatele fiecăreia | `GET /v1/events/{event_id}/situation` |
| `list_decisions` | Deciziile agentului, cele mai noi primele, cu acțiunile, starea lor și rezultatul; argumente `status` și `limit` (între 1 și 200, implicit 50) | `GET /v1/events/{event_id}/agent/decisions` |
| `get_decision` | O decizie întreagă: declanșatorul, explicația, dovezile cu sursa și momentul fiecărei cifre, acțiunile și rezultatul măsurat; argumentul obligatoriu `decision_id`, din `list_decisions` | `GET /v1/events/{event_id}/agent/decisions/{decision_id}` |
| `get_agent_state` | Modul agentului (`off`, `supervised`, `autonomous`), dacă lucrează, este oprit sau în pauză și de ce, și modelul folosit | `GET /v1/events/{event_id}/agent/mode` |
| `list_policies` | Regulile permanente date agentului de organizator | `GET /v1/events/{event_id}/agent/policies` |

`list_decisions` nu are `after_revision`: aduce lista, nu doar ce s-a schimbat.

### Doar citire

Toate cele paisprezece unelte sunt marcate `readOnlyHint` și doar citesc. Prin MCP nu se acceptă, nu se respinge și nu se anulează nicio decizie, nu se schimbă modul agentului, nu se adaugă și nu se șterge nicio regulă permanentă și nu ajunge nicio comandă în coada de comenzi. Toate acestea le face doar omul, din pagina de supraveghere a panoului (`docs/07-panouri-web-design.md`), cu PIN-ul operatorului. Acțiunile agentului nu trec nici ele prin MCP: le execută backendul, după treptele și limitele de mai sus.

Cele șapte unelte de operațiuni cheamă exact funcțiile pe care le cheamă rutele: `operations.get_operations`, `gate_staffing.get_gate_staffing`, `situation.evaluate`, `decisions.list_decisions`, `decisions.get_decision`, `agent_state.get`, `agent_state.list_policies`. O singură diferență: rutele deciziilor rulează întâi trecerea `decisions.tick`, care expiră propunerile și eliberează angajații, deci scrie; uneltele nu o rulează. Trecerea rulează oricum la fiecare tablou operațional primit, la fiecare rezultat de comandă și în bucla agentului.

Un argument greșit (un `status` necunoscut, un `limit` în afara intervalului, un `decision_id` care nu este UUID, un `event_id` care nu are forma unui id) dă o eroare de unealtă cu mesajul citirilor REST, „Resursa nu există.”. O decizie necunoscută dă „Decizia nu există.”, iar un eveniment necunoscut, „Evenimentul nu există.”.

### Ce vede MCP

MCP vede ce vede rolul admin din panou, nimic în plus. Angajații nu au acces la MCP.

- **Doar agregate.** Nicio unealtă nu întoarce ceva despre o persoană, vizitator sau angajat. O cifră despre vizitatori care se sprijină pe 1–9 telefoane are `hidden: true` și nicio valoare; ascuns nu înseamnă zero. Ascunderea ține și la scădere: dacă una dintre părțile `ticket` și `promenade` este ascunsă, se ascunde și cealaltă, ca să nu se poată afla din total. Aceeași regulă ține pentru cifrele despre vizitatori din tabloul operațional și din dovezile deciziilor.
- **Date operaționale.** Angajații pe posturi, porțile, incidentele și standurile nu se ascund sub 10, dar apar doar ca numere pe post și pe rol, fără nume și fără id de om.
- **Date simulate.** Fiecare răspuns cu cifre are câmpul `simulated`; în demo, cifrele vin din simulator. Răspunsurile fără cifre (`get_pois`, `get_agent_state`, `list_policies`) nu îl au.

### Ce nu este în MCP

- Trecerile numărate de fiecare senzor (`GET /v1/events/{event_id}/sensors`): nu au unealtă în v1. Din MCP se vede doar starea senzorilor, în `get_data_quality`, și factorul de scalare calculat din ei.
- Cozile citite la standuri (`GET /v1/events/{event_id}/queues`); o coadă lungă apare doar ca problemă în `get_situation`.
- Publicul pe drum din zonele de apropiere (`GET /v1/events/{event_id}/approach-rings`), programul (`GET /v1/events/{event_id}/lineup`) și zonele (`GET /v1/events/{event_id}/zones`) nu au unelte; sosirile pe intrare din zonele de apropiere ajung în `get_gate_staffing`.
- Chatul cu agentul (`POST /v1/events/{event_id}/agent/chat`): din Claude nu se vorbește cu agentul; motivele lui se citesc din decizii.
- Statisticile unui telefon și punctele de pe harta live (`GET /v1/events/{event_id}/live`): nu ajung niciodată în MCP.
- Orice scriere: nu există unelte de acțiune, nici resurse sau prompturi predefinite. Apelurile nu se trec într-un jurnal de audit.

### Ce poate întreba echipa Nibiru

Fiecare întrebare are răspuns în uneltele de acum:

| Întrebare | Uneltele |
| --- | --- |
| „Câți oameni sunt acum în Nibiru Arena și câți dintre ei au bilet?” | `get_live_occupancy` |
| „Câți oameni cu bilet ajung la porți în următoarea jumătate de oră?” | `get_arrival_forecast` |
| „Câți dintre cei care l-au ales pe artistul care urmează pe scenă sunt deja înăuntru și câți întârzie?” | `get_artist_forecast` |
| „Cât stă lumea în medie la Berăria Nibiru în seara asta?” | `get_dwell_stats` |
| „Cât de mare este eșantionul acum, ce factor de scalare folosiți și merg toți senzorii?” | `get_data_quality` |
| „Unde sunt toaletele și în ce zonă este fiecare?” | `get_pois` |
| „Ce probleme vede acum sistemul, de la cea mai gravă?” | `get_situation` |
| „La care intrare în complex lipsesc angajați pentru următoarele 15 minute?” | `get_gate_staffing` |
| „Ce decizii ale agentului așteaptă acum acceptul omului?” | `list_decisions` |
| „De ce a mutat agentul oameni la Accesul rapid Vest și ce a ieșit după 10 minute?” | `list_decisions`, `get_decision` |
| „În ce mod este agentul și ce reguli i-ați dat?” | `get_agent_state`, `list_policies` |

### Cum se verifică

Testele din `backend/` rulează în CI, cu PostgreSQL:

- `tests/test_mcp_tools.py`: fiecare unealtă întoarce exact JSON-ul rutei ei; uneltele înregistrate sunt exact cele paisprezece din contract, toate de citire; copia `backend/festflow/mcp_tools.json` este identică cu `contracts/mcp/tools.json`; nicio funcție care scrie nu este numită în `mcp_server.py`; un argument greșit dă mesajul REST.
- `tests/test_mcp.py`: tokenul, adresele și originile acceptate, MCP oprit fără token.
- `contracts/scripts/build.py` verifică, la generare, că schema fiecărei unelte este schema rutei ei.

Nu există un test care să parcurgă cardurile din panou și să ceară o unealtă pentru fiecare: unele cifre din panou (senzorii, cozile, inelele de apropiere) nu au unealtă, ca mai sus.

Revizia curentă a specificației MCP, 2026-07-28, are un nucleu fără stare ([anunțul oficial](https://blog.modelcontextprotocol.io/posts/2026-07-28/)). Asta se potrivește cu arhitectura noastră: orice instanță de backend poate răspunde oricărui apel. Vechiul transport HTTP+SSE este marcat ca depreciat ([changelog](https://modelcontextprotocol.io/specification/latest/changelog)), deci nu îl implementăm.

### Cum adaugi serverul în Claude

Pașii urmează documentația dialogului de conectori, care acceptă un token fix pe orice plan ([documentația](https://claude.com/docs/connectors/custom/add-unlisted)). Adăugarea din Claude la adresa publică nu a fost încă făcută și verificată de un om (#97).

1. În Claude, deschide **Customize → Connectors**, apoi **+ Add → Add custom connector**.
2. Pune adresa exactă `https://api.andreinita.com/mcp`, fără `/` la final, și apasă **Continue**.
3. La metoda de conectare alege **API key**, lipește valoarea `MCP_TOKEN` din `~/festflow/infra/.env` de pe server și, la **Send as**, alege **Authorization: Bearer**. Dacă dialogul arată în schimb **Request headers**, alege antetul `authorization` și scrie valoarea ca `Bearer <token>`.
4. Salvează și întreabă: „Ce date are FestFlow acum?”. Claude ar trebui să apeleze `get_data_quality`.

Setările de conectare nu se pot modifica după salvare: la un token nou, șterge conectorul și adaugă-l din nou.

Dacă adăugarea eșuează: 401 înseamnă token greșit sau lipsă; 404, că serverul rulează fără `MCP_TOKEN` sau că adresa are `/` la final; 421, că adresa nu este în lista de adrese acceptate, iar 403, că originea nu este în lista de origini; amândouă listele sunt în `transport_security` din `backend/festflow/mcp_server.py`.
