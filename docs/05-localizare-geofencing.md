# Motorul de localizare și sincronizarea offline

Motorul funcționează în trei trepte, ca să consume baterie doar când datele contează. Aceasta e partea cea mai riscantă a proiectului și merită construită și testată pe teren devreme.

| Treaptă | Când e activă | Ce folosește | Ce trimite |
| --- | --- | --- | --- |
| Pe drum | Doar cu bilet activ, în ziua evenimentului, pe ultimii kilometri până la locație | Serviciul de schimbări semnificative de locație (consum foarte mic) | Trecerea prin inelele de distanță: 5, 4, 3, 2 și 1 km |
| Aproape | Lângă incintă | Geofence pe perimetru și pe porți (`CLMonitor`) | Intrarea și ieșirea din perimetru |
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

## Inelele de distanță pe hartă

**Cerință:** harta arată și drumul spre Nibiru, nu doar incinta: cât de aproape de intrare este fiecare om aflat pe drum, pe inele din kilometru în kilometru, de la 5 km la 1 km. Inele mai depărtate nu folosim: la 50 km nu spun nimic util despre următoarele minute.

Datele există deja. La fiecare inel, telefonul unui vizitator cu bilet trimite un eveniment `approach`, cu distanța și timpul de drum, fără coordonate. Deci serverul știe în ce inel este fiecare, dar nu și în ce direcție: pe hartă apar inele, nu puncte.

| Unde | Ce se vede |
| --- | --- |
| Panoul live | Harta se poate micșora până la 5 km. Cinci cercuri în jurul intrării, fiecare cu numărul de oameni aflați acum în inelul lui și cu sosirile așteptate din el în următoarele 15 minute. Sub 10 telefoane, „prea puțini” |
| iPhone-urile echipei | Apar cu nume în inelul lor, ca pe harta incintei: „iPhone 1 · la 3 km, ajunge în 6 min” |
| Aplicația | Pe ecranul cu harta, înainte de sosire: „Ești la 3 km de intrare, ajungi în 6 minute”, cu inelul în care se află telefonul |

Ce trebuie construit:

- **Backend:** numărul de telefoane pe inel, din ultimul `approach` al fiecărui telefon care nu a intrat încă, cu pragul de 10. Se adaugă la răspunsul de sosiri sau ca mesaj în fluxul live; este o schimbare de contract, deci un PR separat.
- **Panou:** cercurile, cifrele lor și un buton care trece de la incintă la drum.
- **Aplicație:** distanța și inelul, din ce calculează deja motorul de localizare.
- **Demo:** puntea mută un iPhone la 4, 2 și 1 km (`simulate location`), iar inelul lui se schimbă pe panou.

Cu inele atât de apropiate, timpul de drum sosește cu doar câteva minute înainte de intrare. Prognoza corectată se mișcă deci aproape de momentul sosirii, nu cu o oră înainte.

Cine nu are bilet nu apare pe inele: în afara perimetrului nu este urmărit deloc.

După pivot, vederea „Drum” din panou arată și zonele de apropiere din hartă, desenate cu numele intrării spre care duc, iar sub hartă blocul „Spre intrări”: publicul cu bilet pe drum spre fiecare intrare în complex (#106). Cifra este pe intrare, nu pe zonă, tot fără puncte individuale în afara incintei și cu „sub 10” când este ascunsă. Blocul apare doar când serverul trimite lista pe intrări (`gates` din `GET /approach-rings`); până atunci vederea arată ca înainte.

## Zonele de apropiere

**Cerință, după pivotul din 12 decembrie 2026:** agentul de operațiuni trebuie să știe, pentru fiecare poartă, câți oameni sosesc în următoarele 15 minute, ca să afle câți angajați îi trebuie acelei porți (`docs/13-mcp.md`). Inelele spun cât de aproape este fiecare, dar nu și spre ce poartă vine. Zonele de apropiere completează asta.

O zonă de apropiere este un poligon din afara incintei, pe un drum pe care se vine la Nibiru: o gară, o parcare, o stație de navetă, un drum de mers pe jos. Fiecare zonă stă la cel mult 2 km de incintă, cu aproximație, este lată de cel puțin 100 m și duce la exact o poartă publică. Zonele vin din harta demo, odată cu celelalte poligoane.

Ce face telefonul (taskul R11 din `docs/01-semifinala.md`, #104), după contractul C2. Trimiterea zonei stă în spatele setării `APPROACH_ZONES_ENABLED` din configurarea aplicației, oprită implicit; se pornește când backendul numără sosirile pe poartă din zone (#103). Cu setarea oprită sau cu o hartă fără zone, aplicația se poartă exact ca înainte:

| Întrebare | Răspuns |
| --- | --- |
| Ce se potrivește | Poziția telefonului cu poligoanele zonelor de apropiere, **pe telefon**, cu aceeași verificare de poligon ca în incintă |
| Când | Doar în ultimul inel: cât distanța până la locație este cel mult cel mai mic prag din `approach_thresholds_m` (1 km în demo). Mai departe nu se schimbă nimic față de azi |
| Ce se trimite | Doar identificatorul zonei, pe evenimentul `approach`, lângă distanța și timpul de drum care pleacă și azi |
| Ce nu se trimite niciodată | Coordonate din afara incintei: niciuna nu pleacă de pe telefon. Identificatorul zonei este totuși o poziție aproximativă din afara incintei (un poligon lat de cel puțin 100 m). Regula de mai sus, „nicio poziție din afara incintei nu pleacă de pe telefon”, devine deci, odată cu R11, „nicio coordonată din afara incintei”, iar serverul va ști și din ce direcție vine un telefon, nu doar din ce inel |
| Cât de des | O zonă se anunță o singură dată pe seară, ca pragurile de distanță de azi. La intrarea într-o zonă neanunțată pleacă un `approach` cu distanța și timpul de drum de atunci, chiar fără un prag nou; un prag trecut din interiorul unei zone îi poartă id-ul. La ieșirea din zonă nu pleacă nimic |
| Ce ține minte serverul | Ultimul `approach` din seara aceea care numește o zonă hotărăște intrarea telefonului; unul ulterior fără zonă îi mută doar inelul |
| Pentru cine | Aceleași condiții ca la inele: bilet activ, în ziua evenimentului, doar pe drumul spre locație. Cine nu are bilet nu este urmărit în afara perimetrului |
| Precizie | Punctele cu precizie raportată mai slabă de 50 m se ignoră, ca în incintă |
| Când se oprește | Ca azi: după ce telefonul a fost în incintă, în seara aceea nu mai pleacă niciun `approach` |

Un telefon care nu trimite nicio zonă (versiune veche, precizie slabă, drum pe care nu e nicio zonă) rămâne numărat pe inele, iar backendul împarte sosirile lui între porți după intrările recente și spune asta în răspuns.

Logica stă în `LocationCore`, ca Swift pur cu teste, deci se verifică fără telefon: un traseu înregistrat care traversează o zonă, unul care trece pe lângă ea, unul cu precizie slabă și unul care intră în două zone.

Încă deschis:

- **Pozițiile de pe drum au rămas cele de azi.** R11 nu cere poziții mai dese sau mai precise, nu adaugă regiuni urmărite și nu ține aplicația trează mai mult: zona se potrivește cu pozițiile care sosesc oricum. Urmarea: un telefon care primește pe drum doar poziții grosiere (peste 50 m) nu anunță nicio zonă și rămâne numărat doar pe inele, deci intrarea lui poate ieși subnumărată. Dacă merită poziții mai bune pe ultimul kilometru este o hotărâre de produs și de confidențialitate (`docs/10-gdpr-app-store.md`), nu una luată aici.
- Dacă aplicația este închisă chiar cât așteaptă timpul de drum pentru o zonă, zona aceea nu se mai trimite în seara respectivă; la fel se întâmplă azi cu un prag.
- Comportamentul cu GPS real nu se poate verifica fără un telefon pe teren; intră pe lista de teste făcute de un om (#77).

Ce înseamnă pentru confidențialitate este în `docs/10-gdpr-app-store.md`.

## Coada offline

Fiecare eveniment primește un UUID și ora telefonului, apoi se scrie întâi local. Trimiterea se face în loturi printr-un `URLSession` de fundal, când `NWPathMonitor` vede rețea. Serverul ignoră duplicatele după UUID, iar telefonul șterge un eveniment doar după confirmare. Astfel o rețea căzută întârzie datele, dar nu le pierde. Dacă scrierea locală eșuează, de exemplu cu discul plin, evenimentul rămâne în memorie și se reîncearcă; o scriere ruptă la jumătate nu strică evenimentul următor.

## Când serverul uită telefonul

Serverul poate pierde ce a trimis telefonul: seara din demo golită și repornită, o bază de date refăcută. Telefonul își anunță atunci din nou locul, cu intrări noi de la momentul respectiv, în trei situații:

- serverul refuză un eveniment cu `unknown_device`;
- ora serii sare cu peste o oră sau dă înapoi cu peste 2 minute fără ca ceasul să fi fost oprit sau să-și fi schimbat viteza;
- coada e goală și, la două verificări la rând, statisticile serverului pentru acest telefon (`in_venue`, `current_zone_id`) nu arată ce a confirmat el. Verificarea se face doar cât telefonul e în incintă, la 10 secunde cu aplicația deschisă și la 30 în fundal. După o reanunțare, următoarea așteaptă un minut, apoi de fiecare dată dublu, până la 10 minute.

Consecința pentru panouri: „live” înseamnă „ce a ajuns până acum”. Panoul de staff arată cât de proaspete sunt datele, iar rapoartele finale se recalculează după ce sosesc și loturile întârziate.
