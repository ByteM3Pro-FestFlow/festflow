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
- ieșirea se confirmă după două puncte consecutive în afara zonei;
- punctele cu precizie raportată mai slabă de 50 m se ignoră.

## ETA

La fiecare prag de distanță, aplicația cere timpul de drum până la locație (`MKDirections.calculateETA`) și îl trimite serverului. Fără internet, serverul estimează ulterior din distanță și din viteza medie observată. Urmărirea de la distanță se aplică doar celor cu bilet activ, în ziua evenimentului și cu câteva ore înainte de deschidere. Un vizitator fără bilet este urmărit doar cât se află în perimetrul Nibiru; în afara lui, aplicația nu colectează nimic.

## Coada offline

Fiecare eveniment primește un UUID și ora telefonului, apoi se scrie întâi local. Trimiterea se face în loturi printr-un `URLSession` de fundal, când `NWPathMonitor` vede rețea. Serverul ignoră duplicatele după UUID, iar telefonul șterge un eveniment doar după confirmare. Astfel o rețea căzută întârzie datele, dar nu le pierde.

Consecința pentru panouri: „live” înseamnă „ce a ajuns până acum”. Panoul de staff arată cât de proaspete sunt datele, iar rapoartele finale se recalculează după ce sosesc și loturile întârziate.
