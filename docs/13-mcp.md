# Agentul de operațiuni și suportul MCP

Acest fișier descrie două lucruri legate: agentul de operațiuni, care rulează în backend și hotărăște, și serverul MCP, prin care echipa Nibiru întreabă din propriul Claude. Amândouă stau peste același strat de servicii, deci văd aceleași cifre ca panourile.

## Agentul de operațiuni

Agentul se construiește acum, după pivotul din 12 decembrie 2026 (`docs/00-rezumat-decizii.md`). Până când contractul C1 și taskurile din `docs/01-semifinala.md` intră în `main`, tot ce urmează este proiectul hotărât, nu cod existent; numele de endpoint-uri sunt cele din ciorna contractului și se aduc la zi după ea.

### Ce face și ce nu face

- **Vede** ce ar avea sistemul unui organizator real: agregatele din aplicație, senzorii, prognoza, datele de apropiere și datele operaționale (angajați pe posturi, incidente, culoare la porți, cozi la standuri). Nu citește niciodată adevărul din simulator.
- **Nu calculează nicio cifră.** Codul din backend produce fiecare număr și fiecare problemă detectată. Modelul ordonează problemele, alege dintre acțiunile permise și explică în română de ce.
- **Anticipează** cu 15–30 de minute. Dispecerul din simulator reacționează când coada s-a format; agentul mută oameni înainte.
- **Nu înlocuiește dispecerul.** Regulile rulează mai departe sub el.

### Ce primește agentul la fiecare apel

Un context compact, de câțiva kilobytes, construit de cod din aceleași servicii pe care le folosesc panourile și MCP: ora serii, ce cântă și ce urmează, personalul pe fiecare poartă, încărcarea zonelor, incidentele deschise, cele mai lungi cozi la standuri, prognoza pe ora următoare, angajații pe posturi și roluri, regulile permanente active și ultimele decizii cu rezultatele lor. Fiecare cifră își poartă momentul la care a fost calculată. În context nu intră niciodată evenimente brute, nimic pe dispozitiv și niciun grup de vizitatori sub 10.

Agentul este trezit de trei lucruri: o problemă nouă sau agravată din detectorul de situații, un incident nou și un semnal la fiecare zece minute ale serii. O situație produce o singură decizie, iar apelurile la model nu se suprapun.

Detectorul de situații (`situation`) este cod, nu model. Urmărește: o zonă la 80% și la 100% din capacitate, o coadă la stand peste prag, lipsa de personal la o poartă, un incident cu prea puțini oameni sau aproape de termen, un vârf din prognoză în următoarele 20 de minute și date învechite. Gravitatea este o formulă documentată, între 0 și 1. Pragurile exacte se scriu aici când intră taskul A4.

### Acțiunile și cele două trepte de autonomie

Modelul răspunde doar prin apeluri de unelte: câte una pentru fiecare fel de acțiune, plus „nicio acțiune”, cu motiv, și „întreabă omul”, cu o întrebare.

| Acțiune | Treaptă |
| --- | --- |
| Mută angajați de la un post la altul; eliberează angajați | Automată, se poate anula |
| Schimbă numărul de culoare deschise la o poartă | Automată, se poate anula |
| Schimbă numărul de casieri la un stand | Automată, se poate anula |
| Semnalează o zonă | Automată, se poate anula |
| Trimite o notificare vizitatorilor dintr-un loc, cu o alternativă | Cere acceptul omului |
| Închide sau deschide o poartă, o zonă sau o alee | Cere acceptul omului |
| Orice ține de un incident medical sau de securitate | Cere acceptul omului |

Modul agentului schimbă treapta pentru toate:

| Mod | Ce înseamnă |
| --- | --- |
| Oprit | Niciun apel la model, nicio decizie. Dispecerul lucrează singur. |
| Supravegheat | Fiecare acțiune așteaptă o apăsare. |
| Autonom | Cele două trepte de mai sus. |

O propunere pe care nu o acceptă nimeni expiră după un timp fix, măsurat pe ceasul serii. Lista de acțiuni este cea de pornire; cea definitivă este cea din contractul C1, pentru că fiecare acțiune trebuie să aibă o comandă pe care simulatorul o poate executa.

### Limitele din cod

Limitele nu stau în prompt. Fiecare acțiune propusă trece printr-un modul fără model, care răspunde: permisă, cere accept sau refuzată, cu motivul.

- cel mult un număr fix de angajați la o singură mutare;
- un minim de oameni care rămâne la fiecare post, pe rol;
- o pauză între două mutări pe același post;
- o limită de notificări către vizitatori într-un interval.

Fiecare limită este o setare cu nume și cu valoare implicită; valorile se scriu aici când intră taskul A6. O acțiune refuzată se întoarce la model ca eroare, ca să poată alege altceva, cu un număr maxim de încercări. Nicio cale nu execută o acțiune pe care modulul nu a aprobat-o.

Dacă ceasul serii a înaintat prea mult cât a gândit modelul, decizia se verifică din nou pe cifrele proaspete înainte de execuție. Dacă API-ul Claude nu răspunde, agentul notează eroarea, apare ca fiind în pauză și încearcă din nou la următorul declanșator; dispecerul merge mai departe.

### Jurnalul deciziilor

Fiecare decizie se păstrează întreagă, ca omul să o poată înțelege și verifica:

| Câmp | Ce conține |
| --- | --- |
| Momentul | Ora serii și ora reală la care a fost luată |
| Declanșatorul | Ce a trezit agentul |
| Rezumatul și motivul | O propoziție cu ce s-a hotărât și un text scurt cu de ce, în română |
| Dovezile | Cifrele pe care s-a sprijinit: indicatorul, valoarea, serviciul care a produs-o și momentul ei |
| Acțiunile | Felul, parametrii, treapta de autonomie și starea: propusă, în execuție, aplicată, refuzată, respinsă, anulată sau expirată |
| Rezultatul | Aceleași cifre măsurate din nou după zece minute ale serii: înainte și după |
| Modelul | Identificatorul modelului care a răspuns |
| `simulated` | Dacă cifrele vin din simulator |

Omul acceptă, respinge sau anulează din pagina de supraveghere (`docs/07-panouri-web-design.md`). Anularea trimite comanda inversă și nu mai este posibilă după ce situația s-a schimbat; regulile exacte, pe fiecare fel de acțiune, se scriu aici odată cu A6.

### Chatul

Chatul este pentru două lucruri: omul întreabă agentul de ce a făcut ceva și îi dă reguli permanente în cuvintele lui.

- **Poate:** să citească aceleași cifre ca uneltele MCP de citire și deciziile păstrate, deci răspunde la „de ce ai mutat oameni la Vest?” din dovezile deciziei.
- **Nu poate:** să execute o acțiune. Tot ce se execută trece prin bucla agentului și prin limite.
- **Reguli permanente:** un mesaj de felul „nu lăsa niciodată punctul medical sub doi oameni” este propus înapoi ca regulă, iar omul o confirmă. Nu se aplică în tăcere. Regulile active se văd în pagina de supraveghere și se pot șterge.

### Configurare

Cheia API-ului Claude vine din mediul backendului (`ANTHROPIC_API_KEY`), niciodată din repo. Agentul stă în spatele unui flag oprit implicit; cu el oprit nu se face niciun apel la model și toate endpoint-urile existente se poartă ca înainte. Testele folosesc un model înregistrat și nu ating rețeaua.

## Serverul MCP

Serverul MCP este pentru client: echipa Nibiru își conectează propriul Claude și întreabă în limbaj natural tot ce se vede în panouri, inclusiv ce a hotărât agentul și de ce. Regula de proiectare este paritatea: orice cifră din interfață are o unealtă MCP care o returnează.

| Unde | Ce înseamnă | Prioritate |
| --- | --- | --- |
| Serverul MCP al platformei | Cineva din echipa Nibiru întreabă din Claude: „câți oameni mai sunt la Scena centrală și câți pleacă de obicei după artistul ăsta?” sau „ce a hotărât agentul la poarta Vest și ce a ieșit?” | Mare: e funcția care se vede în demo |
| MCP pentru agenții de dezvoltare | Agenții din bucla de implementare pornesc simulatorul și citesc agregatele prin aceleași unelte MCP | Mare: face verificarea automată mai solidă |
| Surse externe (vreme, trafic, vânzări) | Nu avem acces la datele lor, deci rămân în afara demo-ului | Fără |

## Unelte de citire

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

Lista de mai sus este cea a produsului complet. În `main` sunt implementate șase: `get_live_occupancy`, `get_dwell_stats`, `get_arrival_forecast`, `get_artist_forecast`, `get_visitor_split` și `get_data_quality`; `get_pois` este în contract, dar încă neimplementată (#65). Pivotul adaugă, prin contractul C1, cinci unelte de citire:

| Unealtă | La ce răspunde |
| --- | --- |
| `get_situation` | Ce probleme vede acum detectorul: fel, loc, gravitate, cifrele din spate, de când |
| `get_gate_staffing` | Pe fiecare poartă publică: câți sosesc în următoarele 15 minute, câți angajați trebuie, câți sunt, diferența și din ce date s-a calculat |
| `get_operations` | Tabloul operațional: angajați pe posturi, porți, incidente, rezerva de personal, scorul simulatorului, cu vechimea datelor |
| `list_decisions` | Deciziile agentului, cele mai noi întâi |
| `get_decision` | O decizie întreagă: dovezi, acțiuni, stare, rezultat |

## Unelte de acțiune

Toate cer confirmarea unui om înainte de execuție. Niciuna nu este implementată. Acțiunile agentului de operațiuni nu trec prin MCP: le execută backendul, după treptele și limitele de mai sus. Acceptarea, respingerea și anularea unei decizii se fac deocamdată doar din pagina de supraveghere, nu din Claude.

| Unealtă | Ce face |
| --- | --- |
| `send_staff_alert` | Trimite un mesaj echipei unei zone |
| `update_threshold` | Schimbă un prag de alertă sau raportul vizitatori per angajat |
| `run_simulation` | Pornește un scenariu în simulator, de exemplu „ce se întâmplă dacă mutăm artistul la 23:00” |
| `export_report` | Generează raportul unui eveniment |
| `draft_content` | Pregătește o atracție sau o modificare de program ca ciornă, publicată doar de admin |
| `notify_visitors` | Notificare către vizitatorii dintr-o zonă, de exemplu „barul de lângă scenă e liber”; respectă acordul și limitele din `docs/07-panouri-web-design.md`; cea mai sensibilă, deci ultima implementată |

Notificările pentru activările cărora le scade engagement-ul nu trec prin MCP: le trimite automat serverul, după regulile din `docs/07-panouri-web-design.md`, cu textul aprobat dinainte de admin. Confirmarea se cere când notificarea pornește dintr-o conversație cu Claude sau când o hotărăște agentul de operațiuni.

## Resurse și prompturi

- **Resurse:** programul evenimentului, harta zonelor, glosarul indicatorilor. Glosarul contează: fără el, un model poate confunda „utilizatori văzuți” cu „oameni estimați”.
- **Prompturi predefinite:** briefing de început de tură, rezumatul nopții, raport post-eveniment, analiza unui interval orar.

## Reguli de siguranță

- Serverul MCP nu are nicio unealtă care să returneze date despre o persoană. Expune doar agregate, cu același prag minim de 10 persoane ca panourile. Aceeași regulă ține pentru tot ce citește și spune agentul despre vizitatori; angajații pe posturi și incidentele sunt date operaționale și nu se ascund.
- Autentificare: la semifinală, un token fix, trimis de Claude în antetul `Authorization: Bearer`; pentru produs, OAuth. Cine folosește MCP vede ce vede rolul `admin` din panou; angajații nu au acces la MCP.
- După semifinală, fiecare apel de unealtă intră într-un jurnal de audit, cu utilizatorul și parametrii. Încă nu este construit.
- Textele introduse de oameni (descrieri, mesaje) ajung la model marcate ca date, ca să nu poată fi folosite pentru injecție de instrucțiuni.
- Paritatea se verifică automat: un test din CI parcurge cardurile și graficele din panouri și pică dacă vreunul nu are o unealtă MCP corespondentă.

## Implementare

Serverul MCP stă în același backend FastAPI, la `/mcp`, scris cu SDK-ul oficial Python, peste transportul Streamable HTTP. Uneltele sunt învelișuri subțiri peste același strat de servicii ca endpoint-urile REST, deci nu există logică dublată.

Revizia curentă a specificației, 2026-07-28, are un nucleu fără stare ([anunțul oficial](https://blog.modelcontextprotocol.io/posts/2026-07-28/)). Asta se potrivește cu arhitectura noastră: orice instanță de backend poate răspunde oricărui apel. Vechiul transport HTTP+SSE este marcat ca depreciat ([changelog](https://modelcontextprotocol.io/specification/latest/changelog)), deci nu îl implementăm.

În CI apare un pipeline nou: schemele uneltelor se compară cu un instantaneu salvat, iar fiecare unealtă este apelată pe evenimentul simulat de aur și răspunsul se verifică față de valorile cunoscute. Uneltele de citire vin odată cu faza 4, cele de acțiune în faza 6.

Ca echipa Nibiru să-l poată adăuga în Claude, serverul trebuie să fie public pe HTTPS. În demo trece prin același tunel ca restul API-ului, la `https://api.andreinita.com/mcp`.

## Cum adaugi serverul în Claude

Dialogul de conectori din Claude acceptă un token fix, pe orice plan ([documentația](https://claude.com/docs/connectors/custom/add-unlisted)).

1. În Claude, deschide **Customize → Connectors**, apoi **+ Add → Add custom connector**.
2. Pune adresa exactă `https://api.andreinita.com/mcp`, fără `/` la final, și apasă **Continue**.
3. La metoda de conectare alege **API key**, lipește valoarea `MCP_TOKEN` de pe server și, la **Send as**, alege **Authorization: Bearer**. Dacă dialogul arată în schimb **Request headers**, alege antetul `authorization` și scrie valoarea ca `Bearer <token>`.
4. Salvează și întreabă: „Ce date are FestFlow acum?”. Claude trebuie să apeleze `get_data_quality`.

Setările de conectare nu se pot modifica după salvare: la un token nou, șterge conectorul și adaugă-l din nou. Tokenul nu se pune niciodată în adresă, fiindcă adresele ajung în loguri.

Dacă adăugarea eșuează: 401 înseamnă token greșit, 404 că serverul rulează fără `MCP_TOKEN`, iar 421 sau 403 că adresa sau originea nu este în lista din `backend/festflow/mcp_server.py`.
