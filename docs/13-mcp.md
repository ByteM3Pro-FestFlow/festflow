# Agentul de operațiuni și suportul MCP

Acest fișier descrie două lucruri legate: agentul de operațiuni, care rulează în backend și hotărăște, și serverul MCP, prin care echipa Nibiru întreabă din propriul Claude. Amândouă stau peste același strat de servicii, deci văd aceleași cifre ca panourile.

## Agentul de operațiuni

Agentul se construiește acum, după pivotul din 12 decembrie 2026 (`docs/00-rezumat-decizii.md`). Contractul C1 este în `main`; codul agentului din backend nu este încă. Până când taskurile A din `docs/01-semifinala.md` intră în `main`, tot ce urmează este proiectul hotărât și contractul lui, nu cod care rulează.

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

Serverul MCP este pentru client: echipa Nibiru își conectează propriul Claude și întreabă în limbaj natural tot ce se vede în panouri, inclusiv ce a hotărât agentul și de ce. Regula de proiectare este paritatea: orice cifră din interfață are o unealtă MCP care o returnează.

| Unde | Ce înseamnă | Prioritate |
| --- | --- | --- |
| Serverul MCP al platformei | Cineva din echipa Nibiru întreabă din Claude: „câți oameni mai sunt la Scena centrală și câți pleacă de obicei după artistul ăsta?” sau „ce a hotărât agentul la poarta Vest și ce a ieșit?” | Mare: e funcția care se vede în demo |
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
| `get_zone_engagement` | Cât de căutată e o zonă: vizite, timp mediu, câți trec pe lângă și câți se opresc; cât a scăzut față de ora dinainte și dacă merită promovată |
| `get_zone_flows` | De unde vin oamenii într-o zonă și unde merg după |
| `get_gate_counts` | Trecerile numărate de senzori la fiecare intrare, lângă estimarea din aplicație |
| `get_artist_forecast` | Audiența estimată la un concert și orele de vârf ale serii, din preferințe și ETA |
| `get_staffing_recommendation` | Câți oameni de personal sunt necesari pe zonă și oră |
| `get_staffing_requests` | Ce cereri de redistribuire și de promovare sunt deschise și câți au răspuns că pot, că nu pot sau nu au răspuns; doar totaluri, fără nume |
| `compare_events` | Două evenimente sau două seri, pe același indicator |
| `get_data_quality` | Cât de proaspete sunt datele, mărimea eșantionului, factorul de scalare, dacă datele sunt simulate |
| `list_alerts` | Alertele active și istoricul lor |
| `list_attractions`, `get_schedule` | Conținutul din admin: atracții, program, zone |
| `query_metrics` | Interogare liberă, dar restrânsă la indicatori și dimensiuni predefinite, fără SQL brut |

Lista de mai sus este cea a produsului complet. În `main` răspund șase: `get_live_occupancy`, `get_dwell_stats`, `get_arrival_forecast`, `get_artist_forecast`, `get_visitor_split` și `get_data_quality`; ultima răspunde încă în afara contractului (#62), iar `get_pois` este în contract, dar neînregistrată (#65). Pivotul adaugă, prin contractul C1, șapte unelte de citire; cu ele, contractul are paisprezece:

| Unealtă | La ce răspunde |
| --- | --- |
| `get_situation` | Ce probleme vede acum detectorul: fel, loc, gravitate, cifrele din spate, de când |
| `get_gate_staffing` | Pe fiecare poartă publică: câți sosesc în următoarele 15 minute, câți angajați trebuie, câți sunt, diferența și din ce date s-a calculat |
| `get_operations` | Tabloul operațional: angajați pe posturi, porți, incidente, rezerva de personal, scorul simulatorului, cu vechimea datelor |
| `list_decisions` | Deciziile agentului, cele mai noi întâi |
| `get_decision` | O decizie întreagă: dovezi, acțiuni, stare, rezultat |
| `get_agent_state` | Modul agentului și starea lui: activ, oprit sau în pauză, cu motivul |
| `list_policies` | Regulile permanente date de organizator |

Din lista produsului complet, `get_staffing_recommendation` și `list_alerts` sunt acoperite după pivot, pentru porți și pentru probleme, de `get_gate_staffing` și `get_situation`.

### Unelte de acțiune

Toate cer confirmarea unui om înainte de execuție. Niciuna nu este implementată. Acțiunile agentului de operațiuni nu trec prin MCP: le execută backendul, după treptele și limitele de mai sus. Acceptarea, respingerea și anularea unei decizii se fac deocamdată doar din pagina de supraveghere, cu PIN-ul operatorului, nu din Claude.

| Unealtă | Ce face |
| --- | --- |
| `send_staff_alert` | Trimite un mesaj echipei unei zone |
| `update_threshold` | Schimbă un prag de alertă sau raportul vizitatori per angajat |
| `run_simulation` | Pornește un scenariu în simulator, de exemplu „ce se întâmplă dacă mutăm artistul la 23:00”; legat de „ce-ar fi dacă” (S7 din `docs/01-semifinala.md`) |
| `export_report` | Generează raportul unui eveniment |
| `draft_content` | Pregătește o atracție sau o modificare de program ca ciornă, publicată doar de admin |
| `notify_visitors` | Notificare către vizitatorii dintr-o zonă, de exemplu „barul de lângă scenă e liber”; respectă acordul și limitele din `docs/07-panouri-web-design.md`; cea mai sensibilă, deci ultima implementată |

Notificările pentru activările cărora le scade engagement-ul nu trec prin MCP: le trimite automat serverul, după regulile din `docs/07-panouri-web-design.md`, cu textul aprobat dinainte de admin. Confirmarea se cere când notificarea pornește dintr-o conversație cu Claude sau când o hotărăște agentul de operațiuni.

### Resurse și prompturi

- **Resurse:** programul evenimentului, harta zonelor, glosarul indicatorilor. Glosarul contează: fără el, un model poate confunda „utilizatori văzuți” cu „oameni estimați”.
- **Prompturi predefinite:** briefing de început de tură, rezumatul nopții, raport post-eveniment, analiza unui interval orar.

### Reguli de siguranță

- Serverul MCP nu are nicio unealtă care să returneze date despre o persoană. Expune doar agregate, cu același prag minim de 10 persoane ca panourile. Aceeași regulă ține pentru tot ce citește și spune agentul despre vizitatori; angajații pe posturi și incidentele sunt date operaționale și nu se ascund.
- Autentificare: la semifinală, un token fix, trimis de Claude în antetul `Authorization: Bearer`; pentru produs, OAuth. Cine folosește MCP vede ce vede rolul `admin` din panou; angajații nu au acces la MCP.
- După semifinală, fiecare apel de unealtă intră într-un jurnal de audit, cu utilizatorul și parametrii. Încă nu este construit.
- Textele introduse de oameni (descrieri, mesaje) ajung la model marcate ca date, ca să nu poată fi folosite pentru injecție de instrucțiuni.
- Paritatea se verifică automat: un test din CI parcurge cardurile și graficele din panouri și pică dacă vreunul nu are o unealtă MCP corespondentă.

### Implementare

Serverul MCP stă în același backend FastAPI, la `/mcp`, scris cu SDK-ul oficial Python, peste transportul Streamable HTTP. Uneltele sunt învelișuri subțiri peste același strat de servicii ca endpoint-urile REST, deci nu există logică dublată.

Revizia curentă a specificației, 2026-07-28, are un nucleu fără stare ([anunțul oficial](https://blog.modelcontextprotocol.io/posts/2026-07-28/)). Asta se potrivește cu arhitectura noastră: orice instanță de backend poate răspunde oricărui apel. Vechiul transport HTTP+SSE este marcat ca depreciat ([changelog](https://modelcontextprotocol.io/specification/latest/changelog)), deci nu îl implementăm.

În CI apare un pipeline nou: schemele uneltelor se compară cu un instantaneu salvat, iar fiecare unealtă este apelată pe evenimentul simulat de aur și răspunsul se verifică față de valorile cunoscute. Uneltele de citire vin odată cu faza 4, cele de acțiune în faza 6.

Ca echipa Nibiru să-l poată adăuga în Claude, serverul trebuie să fie public pe HTTPS. În demo trece prin același tunel ca restul API-ului, la `https://api.andreinita.com/mcp`.

### Cum adaugi serverul în Claude

Dialogul de conectori din Claude acceptă un token fix, pe orice plan ([documentația](https://claude.com/docs/connectors/custom/add-unlisted)).

1. În Claude, deschide **Customize → Connectors**, apoi **+ Add → Add custom connector**.
2. Pune adresa exactă `https://api.andreinita.com/mcp`, fără `/` la final, și apasă **Continue**.
3. La metoda de conectare alege **API key**, lipește valoarea `MCP_TOKEN` de pe server și, la **Send as**, alege **Authorization: Bearer**. Dacă dialogul arată în schimb **Request headers**, alege antetul `authorization` și scrie valoarea ca `Bearer <token>`.
4. Salvează și întreabă: „Ce date are FestFlow acum?”. Claude trebuie să apeleze `get_data_quality`.

Setările de conectare nu se pot modifica după salvare: la un token nou, șterge conectorul și adaugă-l din nou. Tokenul nu se pune niciodată în adresă, fiindcă adresele ajung în loguri.

Dacă adăugarea eșuează: 401 înseamnă token greșit, 404 că serverul rulează fără `MCP_TOKEN`, iar 421 sau 403 că adresa sau originea nu este în lista din `backend/festflow/mcp_server.py`.
