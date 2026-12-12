# Rezumat și ipoteze

Construim un demo funcțional cap-coadă: o aplicație iOS pentru vizitatori, un backend și două panouri web (staff și admin). Sistemul transformă locația telefoanelor în date operaționale: cine vine și când, câți oameni sunt înăuntru, cât stau și unde.

Nibiru e exemplul potrivit pentru că are exact cele două tipuri de public din cerință: o promenadă deschisă publicului larg și locații cu acces pe bază de bilet, precum Nibiru Arena, unde au loc festivalurile ([program Nibiru](https://zilesinopti.ro/nibiru/)).

Decizii deja luate și ce implică:

| Decizie | Ce înseamnă pentru plan |
| --- | --- |
| Demo pentru echipa Nibiru, la un hackathon | Nu avem acces la datele lor. Biletele, vizitatorii și mișcarea sunt simulate de noi, pe o hartă demo construită după modelul Nibiru. Aplicația se instalează direct pe telefoanele noastre, fără App Store. |
| Doar GPS și geofencing în aplicație | Zonele trebuie să aibă cel puțin 30–40 m lățime. Două baruri lipite devin o singură zonă. |
| Senzori de prezență la intrări, unul la demo | Integrare separată, direct în backend și în panoul de staff. Aplicația nu știe de ei și nu depinde de ei. |
| SwiftUI nativ | Doar iPhone, iOS 17 sau mai nou. Android rămâne în afara demo-ului. |
| Două roluri în panou: admin și user | Adminul vede redistribuirea personalului și trimite întrebarea; userul (angajatul) primește un sondaj și răspunde dacă poate sau nu poate merge în zona respectivă. Serverul MCP vede ce vede adminul. În demo, rolul se alege la intrare, fără parolă. |
| MCP pentru client | Echipa Nibiru întreabă din propriul Claude tot ce se vede în panouri. |
| Backend pe Mac mini M4 cu Omarchy Linux (ARM) | Imagini Docker arm64 și un tunel HTTPS public, prin care ajung la server telefoanele și Claude. |
| Agenți complet autonomi | Niciun PR nu așteaptă aprobare umană. Siguranța vine din verificare independentă, teste de aur și revenire automată. |
| Notificări automate pentru activări | Când scade engagement-ul la o activare, participanții care au acceptat notificări sunt invitați acolo, fără confirmarea adminului. Adminul scrie textul dinainte și poate opri trimiterea. |
| Vizitatorul nu primește recompense | Beneficiul lui rămâne în aplicație: statistici personale și informații despre aglomerație. |
| Stack-ul propus este acceptat | FastAPI, PostgreSQL cu PostGIS, Redis, Next.js, SwiftUI. |

O limită care trebuie spusă din prima: datele vin doar de la vizitatorii care au aplicația și au acceptat localizarea. Sistemul măsoară un eșantion și îl extrapolează, nu numără fiecare om.
