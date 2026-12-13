# Panouri web și design

După pivotul din 12 decembrie 2026 (`docs/00-rezumat-decizii.md`), pagina principală a panoului este cea de supraveghere a agentului de operațiuni. Panourile descrise mai jos rămân: sunt cifrele și harta pe care agentul le folosește și pe care omul le verifică.

## Pagina de supraveghere a agentului

Secțiunea este în `main`, în spatele flagului `AGENT_UI`, citit pe serverul panoului: `AGENT_UI=1` o pornește, orice altceva o lasă oprită. Citește date reale de la backend, prin rutele serverului Next.js (R6): deciziile, modul agentului, regulile, personalul la porți și scorul. Pagina nu mai are date de probă: o parte pe care backendul nu o servește încă spune că nu are date, iar celelalte părți merg mai departe. Nu a rulat încă pe un backend cu agentul pornit, pentru că deciziile, modul și regulile nu sunt în `main` pe partea de backend. Legătura cu harta este în `main` (R5). Chatul (R7) și personalul citit din tabloul operațional (R8) sunt și ele în `main`. Turul demo și testul de fum (R9, R10) sunt în lucru.

Pagina răspunde la o singură întrebare: ce a hotărât agentul și sunt de acord? Omul trebuie să înțeleagă o decizie în trei secunde. Este o secțiune nouă, „Agent”, în aplicația de staff, vizibilă doar adminului, prima în bara laterală; lângă nume stă numărul de propuneri care așteaptă acceptul. Respectă aceleași ghiduri ca restul aplicației (mai jos, „Aplicația de staff după ghidurile Apple”): gândită pentru un ecran de PC, o singură culoare de accent, carduri plate, nimic care pulsează.

| Piesă | Unde | Ce arată |
| --- | --- | --- |
| Modul agentului | O bară subțire sus; pe un ecran lat rămâne vizibilă la derulare | Comutatorul „Oprit”, „Supravegheat”, „Autonom” și starea: activ, sau în pauză cu motivul (de exemplu, API-ul Claude nu răspunde). Trecerea pe „Autonom” cere o confirmare, pe loc, fără fereastră. Cât schimbarea este pe drum, bara spune „Se trece la …”. Omul oprește agentul trecându-l pe „Oprit”; „în pauză” este doar starea în care agentul s-a oprit singur |
| Banda de scor | Sub bara modului | Scorul simulatorului pentru rularea de acum, lângă cele două rulări de referință păstrate: fără dispecer și doar cu dispecer. Patru cifre la vedere; „Toate cifrele” deschide tabelul cu toate unsprezece. Fără colorare și fără „mai bine” sau „mai rău”: cifrele stau una lângă alta. Poartă eticheta „Date simulate” |
| Cardurile porților | Un rând, câte unul pe poartă publică | Câți sosesc în următoarele 15 minute, câți angajați sunt față de câți trebuie, coada și așteptarea de acum, și starea: „Lipsesc 2”, „Acoperit”, „Acoperit cu cei pe drum”, „1 în plus” sau „Închisă”. Sub ele, sursa cifrei și ora ei: zonele de apropiere; „Estimare:” când sosirile sunt împărțite după intrările recente; intrările și coada măsurate, la o poartă din interior, unde sosirile nu se estimează. Fără tablou operațional, cardul spune „fără date”; datele vechi își arată vârsta |
| Fluxul de decizii | Coloana principală, cele mai noi întâi | Pe fiecare card: ce a văzut agentul (două sau trei cifre, cu ora lor), ce a hotărât, de ce într-o propoziție, starea, iar după zece minute ale serii rezultatul, cu înainte și după |
| Inspectorul | Coloana din dreapta | Decizia aleasă, întreagă: dovezile, acțiunile, rezultatul. Fără o decizie aleasă: regulile permanente, care se pot șterge. Harta nu stă în inspector: „Arată pe hartă”, de pe card sau din inspector, duce la harta comună, cu poarta sau zona deciziei scoasă în evidență (un stand se arată prin zona lui) și cu o bară din care „Înapoi la decizie” întoarce la același card. Butonul apare doar când harta poate evidenția locul: locurile din promenadă și incidentele nu îl au. Angajații trimiși de agent prin mutări aplicate apar pe hartă ca „+N” violet, lângă poartă sau lângă cifra zonei |
| Chatul | Un sertar deschis de lângă comutatorul de mod; stă peste pagină | Întrebări către agent, cu răspunsul sosit în flux. Un răspuns care propune o regulă permanentă are confirmarea „Salvează ca regulă”; un răspuns aduce cel mult o propunere. Întrebarea și salvarea cer PIN-ul operatorului. Limite: 8 conversații deschise deodată, 180 de secunde pe răspuns, 40 de mesaje pe conversație; nimic nu limitează încă numărul de întrebări pe minut |

Butoanele unui card depind de starea deciziei, dedusă din acțiunile ei:

| Stare | Ce vede omul | Butoane |
| --- | --- | --- |
| Propusă | „Așteaptă acceptul” și cât mai are până expiră | „Acceptă” (acțiunea principală), „Respinge” |
| În execuție | „Se aplică” | Niciunul |
| Aplicată | „Aplicată”, cu ora serii; dacă o anulare cerută a fost refuzată, și motivul | „Anulează”, cât anularea mai este posibilă |
| În curs de anulare | „Se anulează” | Niciunul |
| Refuzată | „Refuzată”, cu motivul: limita care a oprit-o sau refuzul simulatorului | Niciunul |
| Eșuată | „Eșuată: simulatorul nu a răspuns” | Niciunul |
| Respinsă | „Respinsă” | Niciunul |
| Anulată | „Anulată” | Niciunul |
| Expirată | „Expirată: nu a fost acceptată la timp” | Niciunul |

Reguli care țin pagina corectă:

- Cifrele vin din backend, niciodată calculate în browser; pagina le citește prin rutele serverului Next.js, ca tokenul să nu ajungă în browser.
- Un buton apăsat rămâne dezactivat până vine răspunsul și nu trimite de două ori.
- Comenzile către agent cer PIN-ul operatorului: acceptă, respinge, anulează, schimbarea modului și ștergerea unei reguli. Este același `CONTROL_PIN` ca la camera de control a simulatorului. Citirea rămâne deschisă oricui ajunge la panou. PIN-ul se cere într-o singură fereastră pentru toate comenzile care așteaptă și se ține minte cât e deschisă fila; o comandă nu pleacă de două ori cu același PIN. Fără `CONTROL_PIN` configurat comenzile trec, iar pagina spune: „Fără PIN: oricine are adresa panoului poate da comenzi agentului.” Nimic nu limitează numărul de încercări, deci PIN-ul are 10 cifre sau mai multe (din cifre, fiindcă pagina de PIN a camerei de control deschide pe iPhone tastatura numerică).
- „Anulează” apare doar cât backendul spune că decizia se mai poate anula (`undoable`), nu după un calcul al paginii.
- Fluxul arată cele mai noi 200 de decizii și spune când a tăiat din ele.
- După o comandă, focusul de la tastatură rămâne pe cardul deciziei; dacă acel card iese din listă (de exemplu sub filtrul „Așteaptă acceptul”), focusul trece pe filtrul ales.
- Un grup de vizitatori sub 10 se vede ca „prea puțini”, și pe carduri, și în dovezile unei decizii. Regula se aplică și în browser, ca a doua pază, oricărei cifre marcate ca fiind despre vizitatori. Datele vechi se văd ca vechi, cu vârsta lor, nu ca zero.
- În rezultatul unei decizii, „mai bine” sau „mai rău” apare doar când backendul spune în ce sens e o îmbunătățire și doar din cifre pe care cititorul le vede; lângă o cifră ascunsă nu apare niciun verdict. Verdictul se scoate din valorile afișate: două cifre care se văd egale după rotunjire dau „la fel”.
- Angajații mutați de agent se deosebesc pe hartă de cei mutați de dispecer sau de mână. Angajații sunt violet peste tot.
- Fiecare cifră de pe pagină are o unealtă MCP (`docs/13-mcp.md`).
- Cu flagul oprit, `/admin`, `/user`, `/live` și `/business` arată exact ca înainte.

O decizie fără acțiuni se vede tot în flux, fără butoane: „Nicio acțiune”, cu motivul, sau întrebarea agentului pentru om, la care se răspunde în chat.

Pe un ecran lat, toate rândurile sunt pe toată lățimea: bara modului, banda de scor, cardurile porților, apoi fluxul cu inspectorul în dreapta lui. Pe un ecran îngust ordinea este: modul, porțile, fluxul, inspectorul sau regulile, scorul.

După ce pagina este legată la backend, „Unde e nevoie de oameni” citește necesarul din backend. Calculul din browser (`web/src/lib/personal.ts`) rămâne doar ca rezervă fără server, marcat ca atare.

Mutările agentului și sondajul echipei (mai jos, „Redistribuirea personalului”) nu se amestecă. Cu un backend, „Unde e nevoie de oameni”, tabelul zonelor și echipa angajatului arată personalul din tabloul operațional al serverului, doar de citit: mutările le propune agentul. Cât cifrele vin de la server, cererile de redistribuire și promovările deschise nu se arată și nu se numără; nu se șterg. Sondajul și numărul de angajați scris de admin rămân doar ca rezervă: fără server sau când serverul nu are tabloul operațional, cu eticheta „Calcul în panou”.

## Panoul de staff

Panoul de staff răspunde la o singură întrebare: unde am nevoie de oameni în următoarea oră. Este o pagină web gândită pentru un ecran de PC, cu o variantă îngustă pentru telefon, și arată doar cifre agregate, niciodată persoane.

- **Ocupare acum:** total în incintă și pe fiecare zonă, pe hartă, colorat după gradul de încărcare față de capacitate. Separat pentru public cu bilet și promenadă.
- **Sosiri estimate:** câți oameni ajung în următoarele 15, 30 și 60 de minute.
- **Plecări:** câți au ieșit în ultima oră și câți au rămas, pe curba nopții.
- **Program:** artiștii care urmează, cu audiența prognozată lângă fiecare.
- **Personal recomandat:** număr de oameni per zonă, calculat dintr-un raport vizitatori per angajat stabilit de admin, pentru cel mai mare dintre publicul de acum și cel așteptat peste o oră.
- **Alerte:** zonă peste prag, val de sosiri mai mare decât cel planificat, date mai vechi de câteva minute.
- **Scanare la poartă:** în demo, staff-ul scanează biletele cu camera din browser. Aceste scanări sunt numărătoarea reală față de care se calibrează totul.

Numărătorile de la senzorii de la intrări apar lângă estimările din aplicație, ca cele două surse să poată fi comparate direct.

## De unde vin cifrele

Panoul citește cifrele de la API, după `contracts/openapi.yaml`, la fiecare 2 secunde: ceasul, ocuparea, timpul petrecut, sosirile, prognoza și senzorii. Punctele de pe hartă vin din fluxul live.

- **Serverul are o seară pornită** (răspund ceasul și ocuparea, iar ora e între 18:00 și 06:00): toate cifrele de mai sus vin de acolo, iar în antet apare „Server”. Ora o conduce simulatorul, deci butoanele de derulare dispar.
- **Serverul nu are încă o seară**: panoul arată simularea din browser și întreabă din nou la 10 secunde.
- **Serverul cade în timpul serii**: rămân ultimele cifre și apare „Fără legătură”. Panoul nu trece singur la simulare, ca să nu amestece două seri; pentru simulare se reîncarcă pagina.
- O cifră pe care serverul nu o dă se vede ca „–”. Una ascunsă se vede ca „prea puțini”, iar zona ei nici nu cere, nici nu cedează angajați.

Nu există încă în contract, deci lipsesc când panoul e legat la server: prognoza pe zone peste o oră (necesarul de personal se calculează pentru acum) și filtrul pe fanii unui artist. Engagement-ul și personalul rămân în browser, iar cardul „Zone de promovat” spune asta.

## Roluri: admin și user

Aplicația este aceeași pentru ambele roluri; diferă ce poate face fiecare. Userul este un angajat de la fața locului, nu un vizitator: vizitatorii folosesc doar aplicația de iPhone.

| | Admin (`/admin`) | User, adică angajat (`/user`) |
| --- | --- | --- |
| Cifre, hartă, grafic, artiști, zone | Da | Da |
| Secțiunea „Agent”: fluxul de decizii, modul, regulile permanente, chatul (când flagul e pornit) | Da | Nu |
| „Unde e nevoie de oameni”, cu redistribuirea | Da | Nu |
| „Zone de promovat”, cu trimiterea angajaților și oprirea notificărilor automate | Da | Nu |
| Numărul de angajați pe zonă | Îl modifică | Îl vede |
| Sondajul „Poți merge la …?” | Vede răspunsurile | Răspunde „Pot merge” sau „Nu pot” |
| Ceasul și viteza simulării | Le controlează | Vede ora |

### Aplicația de staff (`/admin` și `/user`)

Cele două roluri folosesc aceeași aplicație web, gândită pentru un ecran de PC și construită după ghidurile Apple (mai jos, „Aplicația de staff după ghidurile Apple”):

- **Bara laterală:** comutatorul de rol (Admin sau Angajat), secțiunile „Acum”, „Seara” și „Zone” (la admin, cu flagul paginii de supraveghere pornit, și „Agent”, prima), legăturile spre Urmărire și Simulare, butonul „Demo” și starea datelor. Lângă „Acum” stă numărul de cereri care așteaptă: la admin cele deschise, la angajat cele fără răspuns.
- **Bara de instrumente:** numele secțiunii și ora serii. Adminul are aici și derularea serii, cât aplicația rulează pe simularea din browser.
- **„Acum”:** cele patru cifre mari și harta live, iar în dreapta, inspectorul cu ce este de făcut. La admin: „Unde e nevoie de oameni” și „Zone de promovat”. La angajat: cererea adminului, zona lui și zonele trecute de 80%. Harta are două vederi, „Incintă” și „Drum”. „Drum” arată inelele de distanță și zonele de apropiere din hartă, desenate plat, cu numele intrării spre care duc, o singură etichetă pe intrare. Când serverul trimite publicul pe drum pe intrări, sub hartă apare blocul „Spre intrări”: câte un rând pe intrare, cu „N oameni pe drum” sau „sub 10”, iar cu secțiunea „Agent” pornită rândul duce la cardul porții. Fără lista de la server, vederea arată doar inelele.
- **„Seara”:** graficul cu cele trei curbe și artiștii care urmează.
- **„Zone”:** tabelul zonelor, în care adminul scrie câți angajați sunt, și senzorii de la intrări.

Angajatul își scrie prenumele și alege zona în inspector, fără parolă; până atunci vede cifrele, harta și zonele ca oricine. O cerere nouă îl aduce pe „Acum”. Cardul ei spune de ce e nevoie de el (cât de plină e zona și câți angajați lipsesc) și arată, pe o schiță a incintei, drumul pe alei din zona lui până acolo, cu distanța și timpul de mers. Timpul e o estimare, la viteza de pieton a simulării (75 m pe minut). După ce adminul confirmă, același card îi spune unde merge; „Am ajuns” îl închide doar pe ecranul lui. Angajatul fără zonă fixă vede cea mai plină zonă în locul zonei lui.

Pe un ecran îngust (telefon), bara laterală devine o bară de file jos, harta are fila ei, iar ce este de făcut trece înaintea cifrelor. Așa poate răspunde un angajat de pe telefon la cererea trimisă de pe PC.

### Redistribuirea personalului

1. Panoul arată adminului zonele care nu au destui angajați pentru ora următoare și din ce zone pot veni alții. O zonă oferă doar oamenii pe care îi are peste necesarul ei.
2. Adminul apasă „Întreabă echipa”. Toți angajații din zonele care pot oferi oameni primesc sondajul.
3. Fiecare angajat răspunde „Pot merge” sau „Nu pot” și se poate răzgândi până la confirmare. Nimeni nu pleacă doar pentru că a răspuns.
4. Adminul vede câți pot, câți nu pot și câți nu au răspuns, apoi confirmă sau anulează. Pleacă primii care au răspuns că pot, cel mult câți poate oferi fiecare zonă.
5. Cei aleși văd „Confirmat: mergi la …”, iar ceilalți care au spus că pot văd că nu mai e nevoie. Numărul de angajați pe zone se actualizează.

Dacă nicio zonă nu are oameni în plus, panoul spune câți trebuie luați din rezervă. O zonă are cel mult o cerere deschisă, iar oamenii ceruți într-o cerere nu mai sunt oferiți în alta.

### Angajați trimiși să promoveze zonele care pierd public

Când scade engagement-ul unei zone (definiția este în `docs/02-indicatori-si-prognoza.md`), adminul poate trimite angajați să o promoveze. Ei vin din grupul angajaților fără zonă fixă, care nu intră în necesarul de personal, ca nicio zonă să nu rămână descoperită.

1. Cardul „Zone de promovat” arată zona, cât a scăzut și câți oameni lipsesc față de cât era de așteptat.
2. Panoul propune de la doi la patru angajați, câte unul la 100 de oameni pierduți, și locul în care să stea: cea mai plină zonă cu acces liber, dacă trece de 60% din capacitate, altfel promenada. Așa se și eliberează un loc aglomerat.
3. Adminul apasă „Întreabă angajații”. Cei fără zonă fixă primesc același fel de sondaj ca la redistribuire: „Poți promova …?”, cu „Pot” sau „Nu pot”.
4. Adminul confirmă, iar cei aleși văd unde merg și ce zonă promovează.
5. Cât durează misiunea, cardul arată engagement-ul zonei față de nivelul de dinaintea scăderii, nu față de ultima oră: altfel zona ar părea revenită doar pentru că și ultima oră a fost slabă. Adminul apasă „Încheie misiunea”, iar angajații redevin disponibili.

Angajații trimiși invită oamenii și le spun ce găsesc în zonă; nu oferă recompense, conform deciziei din `docs/00-rezumat-decizii.md`.

**În demo:** seara simulată are un incident scris în scenariu: Muzeul Planetelor își pierde publicul după 22:40 și și-l recapătă treptat după 01:00, cu sau fără angajați trimiși. Publicul simulat nu reacționează la ei, deci demo-ul arată detectarea și trimiterea lor, nu efectul. Efectul se măsoară abia cu simulatorul sau cu date reale.

### Notificări automate pentru participanți când scade o activare

Când scade engagement-ul unei activări, participanții din apropiere primesc automat o notificare care îi invită acolo. Nimeni nu trebuie să o confirme (regulă dinaintea pivotului; cum stă lângă notificările hotărâte de agent, care cer mereu un accept, este o întrebare deschisă, în `docs/00-rezumat-decizii.md`). O activare este o atracție sau un stand cu zonă proprie pe hartă; fără zonă proprie, engagement-ul ei nu se poate măsura. Scăderea se stabilește cu aceeași regulă ca la trimiterea angajaților, iar cele două se pot folosi împreună.

1. Înainte de eveniment, adminul scrie textul notificării pentru fiecare activare și alege dacă trimiterea automată este pornită. O activare fără text nu trimite nimic.
2. Când scăderea ține cel puțin 10 minute, serverul trimite notificarea. Pragul de timp este provizoriu și evită trimiterea la o variație de moment.
3. Participantul vede notificarea pe telefon, de exemplu „Muzeul Planetelor e liber acum, la câteva minute de tine”. La apăsare, aplicația deschide pagina activării, cu locul pe hartă.
4. Cardul „Zone de promovat” arată că notificarea a plecat, când și la câți participanți, apoi engagement-ul activării față de nivelul de dinaintea scăderii. Tot de acolo, adminul poate opri trimiterea automată, pentru o activare sau pentru toate.

Cine o primește:

- doar cine a acceptat notificări despre activări și este acum în incintă;
- cine se află în altă zonă decât activarea, cu prioritate în zonele aglomerate;
- nu și cei cărora le cântă chiar atunci un artist favorit;
- cel mult o notificare de acest fel pe oră de persoană și una pe seară pentru aceeași activare. Limitele sunt provizorii și se schimbă din admin.

Textul spune ce găsește participantul acolo și nu promite recompense. Pentru că nu o verifică nimeni înainte, notificarea nu se trimite dacă activarea este închisă, dacă datele sunt mai vechi de câteva minute sau dacă ar ajunge la mai puțin de 10 persoane. Dacă între timp activarea trece de 50% din capacitate, trimiterea se oprește, ca să nu mutăm aglomerația dintr-un loc în altul.

**Stare:** cerință pentru produs, încă neconstruită. Are nevoie de endpoint-uri în contracte, de trimitere prin serviciul de notificări Apple și de acordul separat din `docs/10-gdpr-app-store.md`.

### Varianta de demo: notificarea pleacă de pe telefon

**Cerință:** pe iPhone-urile conectate, vizitatorul primește în aplicație o notificare despre activările din apropierea lui.

La semifinală, notificarea nu vine de la server. Aplicația are deja punctele de interes (categoria `activation`, 23 pe harta demo) și poziția telefonului, deci hotărăște singură. Cât serverul nu servește `GET /v1/events/{event_id}/pois`, activările se citesc din harta comună pusă în aplicație, `map/demo-map.geojson`:

1. Vizitatorul este în incintă, cu poziție precisă, și se află la cel mult 60 m de o activare.
2. Aplicația arată o notificare locală, de exemplu „Red Bull e la 40 m de tine”. La apăsare se deschide harta, cu activarea marcată.
3. Aceeași activare nu se anunță de două ori într-o seară și nu vine mai mult de o notificare la 10 minute din ora serii.

Reguli:

- **Acord separat.** Permisiunea de notificări se cere distinct de localizare, cu explicația ei, iar aplicația merge la fel și fără ea (`docs/10-gdpr-app-store.md`).
- **Nimic nu pleacă de pe telefon** în plus: serverul nu află cui i s-a arătat notificarea.
- **În demo:** tragi „iPhone 1” lângă o activare pe harta din panou, iar notificarea apare pe telefon. Pragurile se măsoară pe ceasul evenimentului, ca la vizite.
- **Cum e construită:** distanța din text se rotunjește la 10 m. Fără permisiunea de notificări, activarea apare doar marcată pe hartă. Detaliile sunt în `ios/README.md`, „Activările din apropiere”.
- Textul spune ce găsește vizitatorul acolo și nu promite recompense.

Varianta completă, de mai sus, rămâne pentru finală: acolo serverul alege momentul, după engagement, și trimite prin serviciul Apple.

### Activările alese de vizitator, cu interval și anunț când e mai liber

**Cerință:** vizitatorul își alege în aplicație activările care îl interesează și, dacă vrea, intervalul în care ar merge. De exemplu, la Essence, unde se face machiaj, își „programează” vizita fără o programare propriu-zisă. Aplicația îl anunță când activarea e mai liberă. Scopul are două părți: omul stă mai puțin la rând, iar publicul se împarte mai egal între activări.

Cum merge, pentru vizitator:

1. Din ecranul hărții deschide lista activărilor, bifează „Mă interesează” și, opțional, alege un interval din seara aceea, în pași de un sfert de oră.
2. Când activarea e liberă, el e destul de aproape și e în intervalul ales, primește „Essence e mai liber acum · 3 min de mers”. La apăsare se deschide harta, cu activarea marcată.
3. Pe hartă, zonele se pot colora după aglomerație (liber, se umple, aproape plin, plin), cu aceleași praguri ca în panou și cu starea scrisă în cuvinte, nu doar culoare. Este orientativ.

Anunțul nu trebuie să umple activarea până ajunge omul. Regulile:

- se trimite doar dacă zona activării este liberă și nu a crescut în ultimele trei citiri;
- doar dacă drumul pe jos este scurt, cam sub 6 minute, altfel starea se schimbă până ajunge;
- nu pleacă la toți odată: fiecare telefon așteaptă între 0 și 4 minute, o întârziere proprie lui, și verifică din nou înainte să anunțe;
- cel mult un anunț pe activare pe seară și unul la 10 minute, în total, pe ora serii.

| Ce | La semifinală | Mai târziu |
| --- | --- | --- |
| Cât de liberă e o activare | Încărcarea zonei în care se află; un stand de 5 m nu se poate măsura din GPS. Pe promenadă, unde nu există capacitate, nu se anunță | Senzorii de coadă de la standuri, pe care simulatorul îi are deja |
| Cine primește anunțul | Hotărăște fiecare telefon, cu întârzierea lui | Serverul împarte locurile libere între cei interesați și trimite atâtea anunțuri câte locuri sunt |
| Unde stau alegerile | Doar pe telefon | Pe server, cu acord, ca partenerul să vadă interesul în agregat |

**Recomandări după profil.** Recomandările de activări după vârstă și gen cer date pe care aplicația nu le are și nu le ghicește. Se construiesc doar cu un acord separat, cu profilul completat de vizitator și cu posibilitatea de a-l șterge (`docs/10-gdpr-app-store.md`). Până atunci, recomandările pot porni din ce a ales deja omul: artiștii favoriți și activările bifate.

### Limitele variantei din demo

Rolul se alege la intrare, fără parolă, deci separarea nu este o măsură de securitate. Până există endpoint-urile din `docs/06-backend.md`, numărul de angajați pe zone, cererile și răspunsurile stau în memoria serverului panoului (`/api/echipa`): se văd pe toate dispozitivele, deci adminul întreabă de pe laptop și angajatul răspunde de pe telefon, la cel mult două secunde distanță. Se pierd la repornirea containerului `web`; adminul le poate readuce la început din antet. Fără acel server, rămân în browser, între taburile lui. O parte din colegi răspund simulat; răspunsurile date de oameni reali au prioritate.

## Panoul de admin

Panoul de admin configurează tot ce văd celelalte două aplicații și produce rapoartele de după eveniment. Nimic din conținut nu este scris în codul aplicației.

| Modul | Ce se poate face |
| --- | --- |
| Evenimente și line-up | Creare festival sau zi de promenadă, artiști, scene, ore |
| Editor de zone | Desenarea poligoanelor pe hartă, tip și capacitate pentru fiecare, praguri de distanță pentru ETA |
| Atracții | Titlu, descriere, galerie foto, program, legarea de o zonă, textul notificării automate |
| Bilete | Generare de coduri QR pentru demo; import dintr-un sistem extern prin adaptor |
| Praguri și personal | Raportul vizitatori per angajat, pragurile de alertă, pornirea notificărilor automate și limitele lor pe participant |
| Rapoarte | Curba de ocupare, retenția după fiecare artist, timp petrecut pe zonă, promenadă vs. bilet, prognoză față de realitate, export CSV |
| Simulator | Pornește și controlează telefoanele și senzorii virtuali: scenariu, viteză de derulare, mutarea unui telefon cu mouse-ul pe hartă |

Simulatorul este obligatoriu pentru pitch. Fără mii de telefoane reale, panourile ar fi goale. Demo-ul bun combină o seară simulată, derulată accelerat, cu 2–3 telefoane reale care se văd mișcându-se pe aceeași hartă.

## Pagina de business

Pagina `/business` este pentru echipa comercială a organizatorului și pentru parteneri: cine are două minute vede ce a mers în seara asta, pe zone și pe standuri, magazine și activări. Arată tot ce s-a adunat de la deschidere până acum, se reîmprospătează la 5 secunde și nu trimite nicio comandă. Dacă o sursă nu răspunde, rămân ultimele ei cifre, marcate ca vechi; celelalte secțiuni merg mai departe.

Cifrele vin din două surse, citite deodată de `GET /api/server/business`:

| Ce | De unde | Ce înseamnă |
| --- | --- | --- |
| Zonele | API: `GET /dwell` și `GET /occupancy` | Măsurate pe telefoanele care au aplicația și au acceptat localizarea |
| Standuri, magazine, activări | Simulatorul: `hello.map.queue_sensors` și `status.sensors` (`simulator/PROTOCOL.md`) | Numărate de senzorii virtuali de coadă: adevărul din simulare, nu o măsurătoare pe telefoane |

Pentru zone:

- **Timpul unei zone** este numărul de vizite înmulțit cu durata medie a unei vizite. **Partea din timpul publicului** este acest timp împărțit la suma zonelor cu cifre vizibile: engagement-ul din `docs/02-indicatori-si-prognoza.md`, calculat pe toată seara. Pagina arată toate zonele și le marchează pe cele „cu bilet”.
- **Vizitatorii** sunt estimați: telefoanele cu cel puțin o vizită, înmulțite cu factorul de scalare de acum (oamenii din incintă împărțiți la telefoanele din incintă). Când factorul nu se poate ști, coloana arată telefoane și spune asta.
- **Timpul mediu într-o zonă**, din cifrele de sus, este media vizitelor din toate zonele, ponderată cu numărul de vizite.

Pentru standuri:

- **Opriri** sunt oamenii serviți la o coadă sau opriți la o activare ori atracție, în toată seara și în ultimele 30 de minute.
- **Pierduți la coadă** sunt cei care au plecat din cauza așteptării. Rata este pierduți împărțit la pierduți plus serviți. Un rând cu rata de cel puțin 20% scrie „pierde clienți la coadă”.
- La activări și atracții lumea doar se oprește, deci coloanele de așteptare și de pierduți arată „–”. Din același motiv, cifra „Clienți pierduți la cozi” adună doar categoriile cu o coadă servită.
- Vederile „Pe brand” și „Pe zonă” adună locațiile; ratele se refac din sume, nu se mediază.
- Categoriile sunt cele pe care le trimite simulatorul; pagina nu are o listă a ei. Standurile cu același nume primesc numărul din hartă („Bar 12”).

„Ce merită știut” sunt cel mult patru propoziții scoase din aceleași cifre după reguli fixe, fiecare cu cifra ei: standul cu cea mai mare rată de pierdere dintre cele la care au ajuns cel puțin 50 de oameni, un stand închis lângă care e public, zona cu cea mai mare parte din timpul publicului, zona cu cele mai lungi vizite și brandul cu cele mai multe opriri. Fără date, lista rămâne goală.

Ce se ascunde: orice cifră a serverului care se sprijină pe mai puțin de 10 telefoane apare ca „prea puțini”, rămâne în afara totalului și nu se reface din alte cifre. Pagina arată doar totaluri, niciodată o persoană. Fiecare tabel se descarcă în CSV, cu rândurile din vederea de acum.

## Design

Panoul web se construiește din componente gata făcute, pe Tailwind CSS și shadcn/ui, cu piese din [Watermelon UI](https://ui.watermelon.sh/) pentru schelet și animații. Aplicația de iPhone rămâne SwiftUI nativ și preia aceleași culori și aceeași tipografie, pentru că Watermelon UI este o bibliotecă React și nu se poate folosi în Swift.

### Direcția vizuală

Panoul arată ca o cameră de control folosită noaptea: fundal închis, hartă estompată, iar culoarea apare doar unde poartă o informație.

| Element | Alegere | De ce |
| --- | --- | --- |
| Temă | Întunecată implicit: fundal `#07070A`, suprafețe `#111117`, text `#F5F5F8` | Se citește ușor noaptea și pe un proiector, iar harta și cifrele ies în față |
| Cu bilet | Roz `#FFA0D1` | O singură culoare, aceeași pe hartă, în grafice și în aplicație |
| Promenadă | Albastru deschis `#BCE7FF` | Se distinge clar de roz, inclusiv pentru cei cu deficiențe de vedere a culorilor |
| Încărcarea zonelor | Verde tot mai intens cât zona e sub 80%, galben de la 80%, roșu de la 100%; folosite doar pentru capacitate | Se vede diferența dintre o zonă goală și una de 75%, iar galbenul și roșul apar doar când e o problemă |
| Angajați și prognoza corectată | Violet `#9B78F5` | Nu se confundă cu publicul măsurat |
| Tipografie | Plus Jakarta Sans la titluri și cifre mari, Inter la restul, JetBrains Mono la ore și la etichetele de pe hartă; șase mărimi, cifre de lățime egală | Contoarele nu „dansează” când se schimbă valorile, iar ierarhia se citește dintr-o privire |
| Carduri | Margine de un pixel abia vizibilă, colț de 18, o linie fină de lumină sus, butoane pastilă roz | Panoul e aerisit, iar culoarea rămâne pentru cifre și acțiuni |
| Mișcare | Punctele alunecă între poziții, contoarele se derulează, datele live pulsează discret | Mișcarea arată că sistemul e viu; nimic decorativ |

Culorile, mărimile și cuvintele comune stau în `design/tokens.json`, descris în `design/README.md`. Se schimbă doar acolo.

### Pagina panoului

Așezarea este cea din „Aplicația de staff”, mai sus: bara laterală, bara de instrumente, conținutul și, pe „Acum”, inspectorul din dreapta.

Harta arată zonele, aleile și cele trei intrări, fiecare cu numărul de oameni care au intrat în ultimele 30 de minute. Un punct reprezintă mai mulți oameni, cu factorul scris lângă legendă. Punctele de interes (standuri, toalete, baruri, activări) apar ca pictograme. Când nu încap toate, rămân întâi cele medicale și toaletele, iar restul apar când mărești harta; filtrele de sub hartă arată o singură categorie. Ele nu au cifre, pentru că GPS-ul nu poate spune cine a fost la un stand. Promenada, adică tot ce e în perimetru și nu ține de o zonă, nu are capacitate în hartă, deci apare fără grad de încărcare.

Un clic pe un artist filtrează toată pagina. Un clic pe o zonă îi arată detaliile și o marchează în tabel; filtrarea întregii pagini după zonă rămâne de făcut. Marioneta se activează dintr-un buton de pe hartă.

### Câți oameni sunt unde și cine tocmai a venit

**Cerință:** panoul arată câți oameni sunt în fiecare zonă și te face să simți că vin și pleacă. Când cineva intră într-o zonă, se vede. Nu se știe și nu se arată cine este: fără nume, fără identificator, fără traseu.

**Câți sunt.** Numărul stă direct pe zonă, pe hartă, nu doar în tabel. Sub 10 telefoane scrie „sub 10”, iar zero rămâne zero.

**Cine vine.** Sosirile se adună pe zonă, o dată pe secundă, și apar în trei feluri:

| Ce s-a întâmplat în ultima secundă | Ce se vede |
| --- | --- |
| Au intrat cel puțin 10 telefoane | Conturul zonei se luminează, „+14” se ridică din zonă, contorul se derulează |
| Au intrat între 1 și 9 | Conturul se luminează mai slab, cu textul „a venit cineva”, fără cifră |
| A intrat un telefon de-al nostru, controlat (marionetă sau iPhone) | Punctul lui are etichetă, iar zona anunță „iPhone 1 a intrat în Berăria Nibiru” |

Plecările se văd mai discret, doar prin contor și printr-o estompare scurtă. Nu folosesc roșu, care înseamnă numai aglomerație.

**Fluxul „Se întâmplă acum”.** O listă scurtă lângă hartă, cu ultimele 5–6 momente: „Arena · +14”, „Berăria Nibiru · a venit cineva”. Un clic pe un rând marchează zona pe hartă.

De ce adunate: în seara demo a simulatorului, cele 2.114 telefoane fac circa 21.500 de vizite în zone. Derulate în 10 minute, sunt în jur de 35 pe secundă; o animație pentru fiecare ar fi doar zgomot. La viteză mică, același mecanism arată sosirile aproape una câte una.

**Ce nu se arată niciodată:**

- nume, vârstă, cod de bilet sau identificatorul telefonului;
- legătura dintre două momente, de exemplu „cine a plecat de la Berărie este acum în Arena”;
- textul „a venit cineva” la o zonă cu mai puțin de 10 telefoane: într-un loc aproape gol, cine este acolo ar putea recunoaște omul.

Telefoanele controlate sunt excepția, pentru că sunt ale echipei și nu aparțin unui vizitator.

**De unde vin datele.** Din mesajul `zone_activity` al fluxului live (`ZoneActivity` în `contracts/openapi.yaml`), calculat pe server, ca browserul să nu primească niciodată cifra ascunsă. Ocuparea singură nu ajunge: ea arată doar diferența, deci 12 intrări și 12 ieșiri dau zero.

```json
{
  "as_of": "2025-07-12T21:00:00Z",
  "zones": [
    { "zone_id": "arena", "entered": { "hidden": false, "value": 14 }, "left": { "hidden": true } }
  ],
  "puppets": [
    { "device_id": "9a7c1e44-2b0f-4a8d-8f3e-6d5c4b3a2f11", "label": "iPhone 1", "from_zone_id": "beraria", "to_zone_id": "arena" }
  ]
}
```

**Gata înseamnă:** fără să citească nimic, cineva care privește panoul spune în 5 secunde unde sunt cei mai mulți oameni și unde tocmai au venit alții.

### O singură hartă, pentru urmărire și control

**Pe fiecare pagină este o singură hartă.** Camera de control a simulatorului rămâne o pagină separată, la `/simulare`, și nu se pune într-un cadru lângă harta panoului: două hărți pe aceeași pagină încurcă și sacadează. Harta panoului arată tot ce arată și simularea: oamenii, standurile, activările și atracțiile, cu detaliile care apar pe măsură ce mărești.

Pagina `/live` este și camera de control a serii. Harta este aceeași și arată doar ce a ajuns la API: telefoane, cifre pe zone, senzori. Peste ea, simulatorul adaugă angajații (pătrate violet, culoarea `--ff-staff` din temă, aceeași ca în simulator), cozile de la intrări, zonele și aleile închise și provocările în curs. Opțiunile lui stau în coloana din dreapta, la „Control”, grupate pe ce conduci: public, locuri, personal, provocări, setări.

Intrarea personalului are singurul senzor real. Simularea nu trimite pe nimeni acolo, deci cifra ei crește doar când trece cineva prin fața senzorului, iar fiecare trecere apare în „Se întâmplă acum”. Cardul „Telefoanele noastre” spune câte iPhone-uri sunt conectate și unde este fiecare.

Camera de control proprie a simulatorului (`simulator/`, portul 8765) rămâne pentru depanare: arată oameni unul câte unul și adevărul din simulare, ceea ce panoul nu face.

### Aplicația de staff după ghidurile Apple

Tema comună (#166) cere o interfață simplă, după ghidurile Apple (Human Interface Guidelines). Aplicația de staff le aplică astfel, doar în interiorul ei (`web/src/components/staff/hig.css`); pagina `/live` își păstrează cardurile cu linie de lumină și butonul în degrade, cum a hotărât tema pentru panou:

| Ce | Cum |
| --- | --- |
| Așezare | Bară laterală pentru secțiuni, bară de instrumente cu titlul și comenzile, inspector în dreapta; pe telefon, bară de file |
| Literă | Cele trei familii ale panoului (Plus Jakarta Sans, Inter, JetBrains Mono) și doar cele șase roluri de text din `design/tokens.json`; litera sistemului rămâne pe iPhone |
| Culoare | Una singură de accent, rozul de brand, pentru acțiunea principală și pentru ce e ales; restul sunt culorile cu sens (bilet, promenadă, încărcare, angajați) |
| Carduri | Suprafață plină și contur de un pixel; fără umbră, fără linia de lumină, fără degradeuri |
| Butoane | Acțiunea principală e plină, în culoarea de accent, una pe card; restul sunt gri |
| Mișcare | Doar unde arată o schimbare: cifrele care se derulează, punctele de pe hartă. Nimic nu pulsează ca să atragă privirea |

### De unde vine fiecare piesă

| Piesă | Sursă |
| --- | --- |
| Scheletul paginii, bara laterală, cardurile de cifre | Un șablon de dashboard din Watermelon UI |
| Contoare animate, tranziții, stări de încărcare | Componentele animate din Watermelon UI |
| Butoane, tabele, dialoguri, meniuri | shadcn/ui |
| Grafice | Componenta de grafice din shadcn/ui |
| Hartă | MapLibre GL, cu un stil întunecat propriu |
| Ecranele de iPhone | SwiftUI, Swift Charts și MapKit, cu aceleași culori |

Componentele exacte se aleg la instalare, din catalogul lor. Înainte de a copia cod, verifică licența din repo-ul Watermelon UI: pagina lor spune „gratuit și open source”, dar nu numește licența.

### Cum rămâne designul consecvent când lucrează agenții

- Culorile, razele și spațierile stau într-un singur fișier de variabile; niciun agent nu scrie o culoare direct într-o componentă.
- Componentele de bază se instalează o singură dată, în faza de bază; taskurile ulterioare doar le compun.
- Fiecare PR de interfață atașează o captură de ecran, iar verificatorul o compară cu macheta.
