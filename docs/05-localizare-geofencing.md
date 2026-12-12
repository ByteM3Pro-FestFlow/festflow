# Motorul de localizare și sincronizarea offline

Motorul funcționează în trei trepte, ca să consume baterie doar când datele contează. Aceasta e partea cea mai riscantă a proiectului și merită construită și testată pe teren devreme.

| Treaptă | Când e activă | Ce folosește | Ce trimite |
| --- | --- | --- | --- |
| Departe | Doar cu bilet activ, în ziua evenimentului, la zeci de km de locație | Serviciul de schimbări semnificative de locație (consum foarte mic) | Trecerea prin praguri de distanță, de exemplu 50, 15 și 3 km |
| Aproape | Sub 3 km de locație | Geofence pe perimetru și pe porți (`CLMonitor`) | Intrarea și ieșirea din perimetru |
| În incintă | Înăuntrul perimetrului | Actualizări continue (`CLLocationUpdate.liveUpdates` cu `CLBackgroundActivitySession`), rărite când telefonul stă pe loc | Intrări și ieșiri din zone, plus un punct de locație la 1–2 minute |

## Zonele

iOS permite cel mult 20 de regiuni monitorizate per aplicație, iar Nibiru are mai multe zone decât atât. De aceea sistemul monitorizează doar perimetrul, iar în incintă aplicația verifică singură în ce poligon cade fiecare punct. Poligoanele se descarcă din backend ca GeoJSON, deci zonele se schimbă din panoul de admin fără actualizarea aplicației.

Reguli care compensează imprecizia GPS-ului în mulțime:

- o vizită se înregistrează doar după 2 minute continue în zonă;
- ieșirea se confirmă după două puncte consecutive în afara zonei;
- punctele cu precizie raportată mai slabă de 50 m se ignoră.

## ETA

La fiecare prag de distanță, aplicația cere timpul de drum până la locație (`MKDirections.calculateETA`) și îl trimite serverului. Fără internet, serverul estimează ulterior din distanță și din viteza medie observată. Urmărirea de la distanță se aplică doar celor cu bilet activ, în ziua evenimentului și cu câteva ore înainte de deschidere. Un vizitator fără bilet este urmărit doar cât se află în perimetrul Nibiru; în afara lui, aplicația nu colectează nimic.

## Inelele de distanță pe hartă

**Cerință:** harta arată și drumul spre Nibiru, nu doar incinta: cât de aproape de intrare este fiecare om aflat pe drum, pe inele de distanță.

Datele există deja. La 50, 15 și 3 km, telefonul unui vizitator cu bilet trimite un eveniment `approach`, cu distanța și timpul de drum, fără coordonate. Deci serverul știe în ce inel este fiecare, dar nu și în ce direcție: pe hartă apar inele, nu puncte.

| Unde | Ce se vede |
| --- | --- |
| Panoul live | Harta se poate micșora până la 50 km. Trei cercuri în jurul intrării, fiecare cu numărul de oameni aflați acum în inelul lui și cu sosirile așteptate din el în următoarele 15 minute. Sub 10 telefoane, „prea puțini” |
| iPhone-urile echipei | Apar cu nume în inelul lor, ca pe harta incintei: „iPhone 1 · la 12 km, ajunge în 18 min” |
| Aplicația | Pe ecranul cu harta, înainte de sosire: „Ești la 12 km de intrare, ajungi în 18 minute”, cu inelul în care se află telefonul |

Ce trebuie construit:

- **Backend:** numărul de telefoane pe inel, din ultimul `approach` al fiecărui telefon care nu a intrat încă, cu pragul de 10. Se adaugă la răspunsul de sosiri sau ca mesaj în fluxul live; este o schimbare de contract, deci un PR separat.
- **Panou:** cercurile, cifrele lor și un buton care trece de la incintă la drum.
- **Aplicație:** distanța și inelul, din ce calculează deja motorul de localizare.
- **Demo:** puntea mută un iPhone la 40, 10 și 2 km (`simulate location`), iar inelul lui se schimbă pe panou.

Cine nu are bilet nu apare pe inele: în afara perimetrului nu este urmărit deloc.

## Coada offline

Fiecare eveniment primește un UUID și ora telefonului, apoi se scrie întâi local. Trimiterea se face în loturi printr-un `URLSession` de fundal, când `NWPathMonitor` vede rețea. Serverul ignoră duplicatele după UUID, iar telefonul șterge un eveniment doar după confirmare. Astfel o rețea căzută întârzie datele, dar nu le pierde.

Consecința pentru panouri: „live” înseamnă „ce a ajuns până acum”. Panoul de staff arată cât de proaspete sunt datele, iar rapoartele finale se recalculează după ce sosesc și loturile întârziate.
