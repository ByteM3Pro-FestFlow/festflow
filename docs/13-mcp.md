# Suport MCP

Serverul MCP este pentru client: echipa Nibiru își conectează propriul Claude și întreabă în limbaj natural tot ce se vede în panouri. Regula de proiectare este paritatea: orice cifră din interfață are o unealtă MCP care o returnează.

| Unde | Ce înseamnă | Prioritate |
| --- | --- | --- |
| Serverul MCP al platformei | Cineva din echipa Nibiru întreabă din Claude: „câți oameni mai sunt la Scena centrală și câți pleacă de obicei după artistul ăsta?” | Mare: e funcția care se vede în demo |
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

## Unelte de acțiune

Toate cer confirmarea unui om înainte de execuție.

| Unealtă | Ce face |
| --- | --- |
| `send_staff_alert` | Trimite un mesaj echipei unei zone |
| `update_threshold` | Schimbă un prag de alertă sau raportul vizitatori per angajat |
| `run_simulation` | Pornește un scenariu în simulator, de exemplu „ce se întâmplă dacă mutăm artistul la 23:00” |
| `export_report` | Generează raportul unui eveniment |
| `draft_content` | Pregătește o atracție sau o modificare de program ca ciornă, publicată doar de admin |
| `notify_visitors` | Notificare către vizitatorii dintr-o zonă, de exemplu „barul de lângă scenă e liber”; respectă acordul și limitele din `docs/07-panouri-web-design.md`; cea mai sensibilă, deci ultima implementată |

Notificările pentru activările cărora le scade engagement-ul nu trec prin MCP: le trimite automat serverul, după regulile din `docs/07-panouri-web-design.md`. Confirmarea se cere doar când notificarea pornește dintr-o conversație cu Claude.

## Resurse și prompturi

- **Resurse:** programul evenimentului, harta zonelor, glosarul indicatorilor. Glosarul contează: fără el, un model poate confunda „utilizatori văzuți” cu „oameni estimați”.
- **Prompturi predefinite:** briefing de început de tură, rezumatul nopții, raport post-eveniment, analiza unui interval orar.

## Reguli de siguranță

- Serverul MCP nu are nicio unealtă care să returneze date despre o persoană. Expune doar agregate, cu același prag minim de 10 persoane ca panourile.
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
