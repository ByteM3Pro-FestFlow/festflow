# Rezumat și ipoteze

Construim un agent AI de operațiuni pentru un festival, supravegheat de un om. Sub el rămâne demo-ul funcțional cap-coadă construit până acum: o aplicație iOS pentru vizitatori, un backend, panouri web, un server MCP și un simulator. Sistemul transformă locația telefoanelor în date operaționale (cine vine și când, câți oameni sunt înăuntru, cât stau și unde), iar agentul hotărăște pe baza lor ce e de făcut.

## Pivotul din 12 decembrie 2026

**Ce s-a hotărât.** Până în seara de 12 decembrie, FestFlow era un panou cu fluxul mulțimii. Prea multe echipe de la hackathon au aceeași idee, așa că produsul se schimbă:

1. **Produsul este un agent de operațiuni.** Vede toate datele sistemului, hotărăște ce e de făcut (unde lipsesc angajați, ce poartă va fi depășită, ce bar are coadă, unde e nevoie de oameni la un incident), execută singur o parte din decizii și le propune pe celelalte.
2. **Omul supraveghează.** Organizatorul urmărește fluxul de decizii, le acceptă pe cele sensibile dintr-o apăsare, poate anula o acțiune aplicată, cât anularea mai este posibilă, și poate opri agentul. Prin chat îl întreabă de ce a făcut ceva și îi dă reguli permanente, în cuvintele lui.
3. **Hărțile, panourile și simulatorul rămân.** Sunt lumea în care acționează agentul și dovada că deciziile lui merg: mulțimea de pe hartă reacționează.
4. **Zonele de apropiere rămân.** Știind spre ce intrare se îndreaptă oamenii aflați pe drum, sistemul află pentru fiecare poartă câți sosesc în următoarele 15 minute, deci câți angajați îi trebuie. Cifra este un card pentru organizator și principalul declanșator al agentului.
5. **Simulatorul devine mai bun**, pentru că trebuie să arate deciziile agentului și să le dea un scor.

**De ce.** Un panou arată o problemă și lasă omul să o rezolve. Agentul o vede cu 15–30 de minute înainte, hotărăște și explică, iar omul rămâne cel care răspunde. Asta ne deosebește de celelalte echipe și folosește tot ce am construit: cifrele, harta, simulatorul și MCP.

**Cum se așază straturile.**

| Strat | Există? | Rol |
| --- | --- | --- |
| Dispecerul din simulator (`simulator/src/festflow_sim/engine/dispatch.py`) | Da | Reflexe după reguli, la 30 de secunde ale serii: calculează necesarul de angajați, îi mută, notează fiecare decizie cu motivul ei și ține un scor |
| Agentul (Claude, în backend) | Se construiește acum | Anticipează cu 15–30 de minute, hotărăște peste mai multe domenii, are și alte pârghii decât mutarea personalului, urmează regulile scrise de organizator și se explică |
| Omul | — | Supraveghează, acceptă, anulează, oprește agentul |

Agentul supraveghează dispecerul, nu îl înlocuiește. Dispecerul rulează mai departe dedesubt, deci seara nu depinde doar de agent. Angajații trimiși de agent rămân la post exact ca aceia trimiși de mână, până sunt eliberați (regula 5 a dispecerului, în `simulator/README.md`).

**Ce implică, pentru toate componentele.**

| Regulă | Ce înseamnă |
| --- | --- |
| Modelul nu calculează nicio cifră | Fiecare cifră și fiecare problemă detectată vine din cod determinist din backend. Modelul ordonează, alege dintre acțiunile permise și explică. |
| Agentul vede doar ce ar avea sistemul unui organizator real | Agregatele din aplicație, senzorii, prognoza, datele de apropiere și datele operaționale: angajați pe posturi, incidente, culoare la porți, cozi la standuri. Nu citește niciodată adevărul din simulator; acela se folosește doar la scor. |
| Doar agregate, grupuri de cel puțin 10 | Regula existentă se aplică la tot ce citește și spune agentul despre vizitatori. Angajații pe posturi și incidentele sunt date operaționale și nu se ascund. |
| Limitele stau în cod, nu în prompt | Maximul de angajați la o mutare, minimul pe post, pauza între două mutări pe același post, limita de notificări către vizitatori. O comandă refuzată se întoarce la model ca eroare. |
| Două trepte de autonomie | Mutările interne care se pot anula (angajați între posturi, culoare la porți, oameni la standuri) se execută automat. Tot ce ajunge la vizitatori, închiderea unei porți, a unui stand, a unei zone sau alei și orice ține de un incident medical sau de securitate cere o apăsare a omului. Tabelul pe fiecare acțiune este în `docs/13-mcp.md`. |
| Ceasul | Simulatorul rulează implicit la 72×: un apel de zece secunde la model costă atunci douăsprezece minute ale serii. Momentele agentului rulează la 10–24×. |
| Fără API-ul Claude | Agentul intră vizibil în pauză, iar dispecerul merge mai departe. |

Detaliile sunt în `docs/13-mcp.md` (agentul și uneltele), `docs/07-panouri-web-design.md` (pagina de supraveghere), `docs/09-simulator-harta-demo.md` (legătura cu simulatorul și scorul) și `docs/05-localizare-geofencing.md` (zonele de apropiere). Planul pe valuri este în `docs/01-semifinala.md`.

## De ce Nibiru și ce era deja hotărât

Nibiru e exemplul potrivit pentru că are exact cele două tipuri de public din cerință: o promenadă deschisă publicului larg și locații cu acces pe bază de bilet, precum Nibiru Arena, unde au loc festivalurile ([program Nibiru](https://zilesinopti.ro/nibiru/)).

Decizii deja luate și ce implică:

| Decizie | Ce înseamnă pentru plan |
| --- | --- |
| Demo pentru echipa Nibiru, la un hackathon | Nu avem acces la datele lor. Biletele, vizitatorii și mișcarea sunt simulate de noi, pe o hartă demo construită după modelul Nibiru. Aplicația se instalează direct pe telefoanele noastre, fără App Store. |
| Doar GPS și geofencing în aplicație | Zonele trebuie să aibă cel puțin 30–40 m lățime. Două baruri lipite devin o singură zonă. |
| Senzori de prezență la intrări, unul la demo | Integrare separată, direct în backend și în panoul de staff. Aplicația nu știe de ei și nu depinde de ei. |
| SwiftUI nativ | Doar iPhone, iOS 17 sau mai nou. Android rămâne în afara demo-ului. |
| Două roluri în panou: admin și user | Adminul supraveghează agentul, vede redistribuirea personalului și trimite întrebarea; userul (angajatul) primește un sondaj și răspunde dacă poate sau nu poate merge în zona respectivă. Serverul MCP vede ce vede adminul. În demo, rolul se alege la intrare, fără parolă. |
| MCP pentru client | Echipa Nibiru întreabă din propriul Claude tot ce se vede în panouri. |
| Backend pe Mac mini M4 cu Omarchy Linux (ARM) | Imagini Docker arm64 și un tunel HTTPS public, prin care ajung la server telefoanele și Claude. |
| Agenți complet autonomi | Niciun PR nu așteaptă aprobare umană. Siguranța vine din verificare independentă, teste de aur și revenire automată. |
| Notificări automate pentru activări | Când scade engagement-ul la o activare, participanții care au acceptat notificări sunt invitați acolo, fără confirmarea adminului. Adminul scrie textul dinainte și poate opri trimiterea. Această regulă este dinaintea pivotului și privește doar textele aprobate dinainte; o notificare hotărâtă de agent așteaptă mereu o apăsare a omului. Dacă cele două rămân separate este o întrebare deschisă, pentru echipă. |
| Vizitatorul nu primește recompense | Beneficiul lui rămâne în aplicație: statistici personale și informații despre aglomerație. |
| Stack-ul propus este acceptat | FastAPI, PostgreSQL cu PostGIS, Redis, Next.js, SwiftUI. |

O limită care trebuie spusă din prima: datele vin doar de la vizitatorii care au aplicația și au acceptat localizarea. Sistemul măsoară un eșantion și îl extrapolează, nu numără fiecare om.
