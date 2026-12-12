# Motorul de localizare și sincronizarea offline

Motorul funcționează în trei trepte, ca să consume baterie doar când datele contează. Aceasta e partea cea mai riscantă a proiectului și merită construită și testată pe teren devreme.

| Treaptă | Când e activă | Ce folosește | Ce trimite |
| --- | --- | --- | --- |
| Departe | Doar cu bilet activ, în ziua evenimentului, la zeci de km de locație | Serviciul de schimbări semnificative de locație (consum foarte mic) | Trecerea prin praguri de distanță, de exemplu 50, 15 și 3 km |
| Aproape | Sub 3 km de locație | Geofence pe perimetru și pe porți (`CLMonitor`) | Intrarea și ieșirea din perimetru |
| În incintă | Înăuntrul perimetrului | Actualizări continue (`CLLocationManager`, cu acces în fundal și fără pauze automate) | Intrări și ieșiri din zone, plus un punct de locație la 1–2 minute |

În incintă nu se folosește `CLLocationUpdate.liveUpdates`: când telefonul stă pe loc, sistemul suspendă aplicația, deci ar tăcea tocmai omul care stă la masă, iar după 30 de minute serverul l-ar socoti plecat. Costul este consumul de baterie cât omul e în incintă, încă nemăsurat pe un telefon real.

De la iOS 18, accesul „Întotdeauna” ține supravegherea în fundal doar cu o `CLServiceSession` deschisă de aplicație.

## Zonele

iOS permite cel mult 20 de regiuni monitorizate per aplicație, iar Nibiru are mai multe zone decât atât. De aceea sistemul monitorizează doar perimetrul, iar în incintă aplicația verifică singură în ce poligon cade fiecare punct. Poligoanele se descarcă din backend ca GeoJSON, deci zonele se schimbă din panoul de admin fără actualizarea aplicației.

Reguli care compensează imprecizia GPS-ului în mulțime:

- o vizită se înregistrează doar după 2 minute continue în zonă;
- ieșirea se confirmă după două poziții consecutive în afara zonei; trecerea timpului fără o poziție nouă nu confirmă nimic;
- vizita se încheie cu ora și locul ultimului moment în care telefonul a fost văzut înăuntru, și după o pauză în urmărire (aplicație oprită, telefon fără semnal); nicio poziție din afara incintei nu pleacă de pe telefon;
- punctele cu precizie raportată mai slabă de 50 m se ignoră;
- fără o poziție bună timp de 2 minute reale, telefonul nu mai trimite puncte: nu mai știe unde este;
- un punct pleacă pe loc, înaintea minutului, doar la un salt: cel puțin 30 m, peste eroarea raportată a celor două poziții, și mai repede de 15 m/s. Așa se vede în panou telefonul mutat în demo, fără ca zgomotul GPS-ului să trimită puncte.

Cu seara accelerată, punctele rămân la 1–2 minute ale serii, dar cel mult unul pe secundă reală.

Sub o locație simulată, ca în demo, un telefon care stă pe loc poate primi poziția o singură dată. Aplicația o cere atunci din nou: după 20 de secunde de liniște, iar cât o ieșire își așteaptă a doua poziție, după 2,5 secunde. Cu GPS adevărat pozițiile vin cam o dată pe secundă și nu se ajunge aici.

## ETA

La fiecare prag de distanță, aplicația cere timpul de drum până la locație (`MKDirections.calculateETA`) și îl trimite serverului. Fără internet, serverul estimează ulterior din distanță și din viteza medie observată. Urmărirea de la distanță se aplică doar celor cu bilet activ, în ziua evenimentului și cu câteva ore înainte de deschidere. Un vizitator fără bilet este urmărit doar cât se află în perimetrul Nibiru; în afara lui, aplicația nu colectează nimic.

Pragurile sunt doar pentru drumul spre locație: după ce telefonul a fost în incintă, în seara aceea nu mai pleacă niciunul, și niciunul cât distanța crește. Plecarea acasă nu trimite `approach`.

## Coada offline

Fiecare eveniment primește un UUID și ora telefonului, apoi se scrie întâi local. Trimiterea se face în loturi printr-un `URLSession` de fundal, când `NWPathMonitor` vede rețea. Serverul ignoră duplicatele după UUID, iar telefonul șterge un eveniment doar după confirmare. Astfel o rețea căzută întârzie datele, dar nu le pierde. Dacă scrierea locală eșuează, de exemplu cu discul plin, evenimentul rămâne în memorie și se reîncearcă; o scriere ruptă la jumătate nu strică evenimentul următor.

## Când serverul uită telefonul

Serverul poate pierde ce a trimis telefonul: seara din demo golită și repornită, o bază de date refăcută. Telefonul își anunță atunci din nou locul, cu intrări noi de la momentul respectiv, în trei situații:

- serverul refuză un eveniment cu `unknown_device`;
- ora serii sare cu peste o oră sau dă înapoi cu peste 2 minute fără ca ceasul să fi fost oprit sau să-și fi schimbat viteza;
- coada e goală și, la două verificări la rând, statisticile serverului pentru acest telefon (`in_venue`, `current_zone_id`) nu arată ce a confirmat el. Verificarea se face doar cât telefonul e în incintă, la 10 secunde cu aplicația deschisă și la 30 în fundal. După o reanunțare, următoarea așteaptă un minut, apoi de fiecare dată dublu, până la 10 minute.

Consecința pentru panouri: „live” înseamnă „ce a ajuns până acum”. Panoul de staff arată cât de proaspete sunt datele, iar rapoartele finale se recalculează după ce sosesc și loturile întârziate.
