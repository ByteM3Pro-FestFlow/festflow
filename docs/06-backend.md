# Backend

Pentru demo ajunge un singur serviciu API cu o bază de date PostgreSQL și un proces de agregare, pornite cu Docker Compose pe un singur server. Propunere de stack, deschisă la schimbări: FastAPI, PostgreSQL cu PostGIS, Redis pentru starea live și un singur proiect web (React sau Next.js) pentru ambele panouri.

## Model de date

| Tabel | Ce ține |
| --- | --- |
| `users` | Cont, acorduri date cu dată și versiune, identificator pseudonim pentru analiză |
| `devices` | Telefon real sau virtual; cele virtuale sunt marcate, ca să poată fi filtrate |
| `events` | Festival sau zi de promenadă: interval, locație, perimetru |
| `tickets` | Cod semnat, eveniment, stare (emis, înregistrat în cont, scanat la poartă), ora scanării |
| `artists`, `performances` | Line-up: artist, scenă, oră de început și de sfârșit |
| `zones` | Poligon, tip (perimetru, poartă, scenă, bar, stand, atracție), capacitate, eveniment opțional |
| `attractions` | Titlu, descriere, galerie, program, zona de care aparține |
| `preferences` | Artiștii favoriți în ordine și atracțiile bifate, per utilizator și eveniment |
| `location_events` | Evenimentele brute de la telefon, doar adăugate, cu UUID unic |
| `sensors` | Senzor, poarta la care stă, tip, real sau virtual |
| `sensor_readings` | Treceri numărate pe interval, pe direcție dacă senzorul o distinge |
| `visits` | Derivat: utilizator, zonă, intrare, ieșire, durată |
| `staff` | Angajat: nume, rol (`admin` sau `user`), zona în care lucrează acum; lipsește la angajații fără zonă fixă |
| `staff_requests` | Cerere de redistribuire sau de promovare: zona care are nevoie, pentru promovare și locul în care stau angajații trimiși și ora la care s-a încheiat misiunea, câți oameni, din ce zone și câți din fiecare, stare (deschisă, confirmată, anulată) |
| `staff_responses` | Răspunsul unui angajat la o cerere: poate sau nu poate, ora; unul singur per angajat și cerere, se poate schimba cât timp cererea e deschisă |
| `notification_consents` | Acordul pentru notificări despre activări, cu dată și versiune, și tokenul de notificare al telefonului; se șterge la retragerea acordului |
| `notification_campaigns` | O notificare trimisă automat: activarea, textul, zonele țintă, scăderea care a pornit-o, ora, câți au primit-o |
| `notification_deliveries` | Cui i s-a trimis și când, doar ca să se respecte limita pe oră și pe seară; se șterge odată cu evenimentele brute |
| `aggregates` | Derivat, pe intervale de 5 minute: ocupare pe zonă, sosiri estimate, plecări, numărători de senzor, pe tip de public |

## Grupuri de endpoint-uri

- Autentificare și cont, inclusiv export și ștergere date
- Bilete: înregistrare în cont, scanare la poartă
- Conținut: evenimente, line-up, zone (GeoJSON), atracții
- Preferințe
- Ingestie: primire de loturi de evenimente, idempotentă
- Statisticile vizitatorului
- Flux live pentru panoul de staff (Server-Sent Events sau WebSocket)
- Personal: numărul de angajați pe zonă, creare, confirmare și anulare de cerere (doar `admin`), încheierea unei misiuni de promovare (doar `admin`), răspuns la cerere (`user`); cererile noi și confirmările ajung în panou prin fluxul live
- Notificări: acordul și tokenul telefonului (aplicația); textul pe activare, pornirea și oprirea trimiterii automate, rezultatul (doar `admin`)
- Administrare și rapoarte, cu export CSV

Grupurile „Personal” și „Notificări” nu sunt încă în `contracts/openapi.yaml`: au nevoie de un PR de contract. Rolul se verifică în backend, nu doar în interfață. La confirmare, backend-ul alege angajații și schimbă zonele într-o singură tranzacție, ca două confirmări simultane să nu mute același om.

## Procesare

1. Ingestia validează lotul și îl scrie în `location_events`.
2. Un proces transformă intrările și ieșirile în `visits`. O vizită fără ieșire se închide automat dacă telefonul tace mai mult de un prag configurabil.
3. La fiecare minut se recalculează `aggregates` și factorul de scalare din biletele scanate.
4. Tot atunci se verifică engagement-ul activărilor. Dacă regulile din `docs/07-panouri-web-design.md` sunt îndeplinite, notificarea pleacă automat, o singură dată pentru fiecare scădere.
5. Panoul de staff primește noile valori prin fluxul live.

Prognoza pe artist și pe ore de vârf este descrisă în `docs/02-indicatori-si-prognoza.md`: pornește din preferințele declarate la înregistrarea biletului și se corectează live cu ETA-ul fiecărui telefon. Un model învățat are sens abia când există date din mai multe evenimente.

La scară de festival mare s-ar schimba două lucruri: o coadă de mesaje între ingestie și procesare și o bază de date pentru serii de timp pentru evenimentele brute.
