# Simulatorul FestFlow

Telefoane și senzori virtuali pentru demo: motorul care derulează o seară pe harta demo, camera de control din browser din care îl conduci și unealta care generează harta comună din `map/`. Starea și deciziile sunt în [`PROGRES.md`](PROGRES.md).

## Pornire

Din `simulator/`, cu [uv](https://docs.astral.sh/uv/):

```bash
uv sync
uv run festflow-sim run                 # camera de control, la http://127.0.0.1:8765
```

Rularea pornește oprită, la ora 17:00 a serii simulate; apasă „Pornește”, sau pornește-o direct cu `--start`. Alte opțiuni:

```bash
uv run festflow-sim run --scenario seara-mica --port 8766
uv run festflow-sim run --events-out seara.jsonl          # scrie și tot ce trimite într-un fișier
uv run festflow-sim run --start --speed 360               # pornește singură, la 360×
FESTFLOW_API_URL=http://127.0.0.1:8000 FESTFLOW_API_TOKEN=… uv run festflow-sim run --publish
FESTFLOW_API_URL=http://127.0.0.1:8000 FESTFLOW_API_TOKEN=… uv run festflow-sim run --publish --operations
```

`--speed` dă viteza de pornire (0,1–3600, implicit 72). Dacă scenariul programează schimbări de viteză (`[[clock]]`, mai jos), ele o înlocuiesc la orele lor. Pentru seara demo, pas cu pas, vezi [Seara demo, cap-coadă](#seara-demo-cap-coadă).

Cu `--publish`, simulatorul trimite la API ce produc telefoanele și senzorii virtuali, pe aceeași cale ca telefoanele reale: înregistrează telefoanele, pune ceasul evenimentului și trimite loturi de cel mult 1.000, pe care le ține în coadă până la confirmare. Doar un lot refuzat cu 422 se aruncă; la orice altă eroare se reîncearcă. Tokenul vine doar din mediu, nu se scrie nicăieri.

Tot cu `--publish` pleacă și citirile senzorilor virtuali de coadă, la `POST /v1/queue-readings`: câți oameni așteaptă la fiecare stand (`waiting`) și, la standurile cu coadă servită, așteptarea estimată (`wait_seconds`; la activări și atracții lipsește). Un senzor trimite cam la 30 de secunde simulate, imediat ce coada lui s-a schimbat cu cel puțin 3 oameni și doar la 2 minute simulate cât coada rămâne goală. Pleacă cel mult o cerere pe secundă reală, cu cel mult 500 de citiri; la viteze mari, când se strâng mai multe, se păstrează doar cea mai nouă citire a fiecărui senzor. Ca la senzorii de la porți, o cădere de rețea simulată nu le oprește, iar o rulare nouă le aruncă pe cele vechi. Un API care nu are încă adresa (404) nu oprește restul publicării: se spune o singură dată și se reîncearcă la 30 de secunde reale. Citirile de coadă nu intră în fișierul `--events-out` și nici în fluxul de aur.

Cu `--publish --reset-api`, fiecare rulare nouă cere întâi API-ului să golească seara (`POST /v1/simulation/reset`). Fără el, datele rulării vechi rămân pe server. Folosește-l doar pe un API al tău: șterge datele simulate ale tuturor celor care îl folosesc.

Cu `--publish`, marionetele se trag și din panoul FestFlow. Simulatorul citește `GET /v1/simulation/puppets` de cinci ori pe secundă, iar când `sequence` a unei marionete crește, o mută în motor la ținta din panou, trecută din `lat`/`lon` în metri; mutarea ajunge în motor în mai puțin de o secundă reală și nu oprește rularea. Se mută doar marionetele rulării curente: iPhone-urile pe care le conduce puntea de pe Mac și marionetele altor rulări sunt lăsate în pace. Prima citire a unei marionete și o `sequence` mai mică decât cea văzută ultima dată (după `POST /v1/simulation/reset`) doar fixează reperul, nu sunt mutări.

Cu `--publish --operations` (sau `FESTFLOW_OPERATIONS=1` în mediu, pentru Docker), simulatorul trimite și tabloul operațional, la `PUT /v1/simulation/operations`: vezi [Tabloul operațional](#tabloul-operațional). Tot cu ea citește și aplică comenzile din coada backend-ului: vezi [Coada de comenzi](#coada-de-comenzi). Fără opțiune, nu se construiește și nu pleacă niciun tablou, nu se citește coada, iar simulatorul se poartă exact ca înainte. `--operations` fără `--publish` oprește comanda cu codul 2; variabila de mediu fără `--publish` nu are efect.

Cu `--wait-for-start`, API-ul rămâne neatins (nici golire, nici ceas) până la prima comandă care pornește seara: „Pornește”, un pas sau „Repornește”. Așa rulează în Docker, ca o repornire a containerului să nu șteargă singură seara. Motorul nu își ține starea pe disc, deci după o repornire „Pornește” începe o seară nouă, de la 17:00.

## Seara demo, cap-coadă

Scenariul `seara-demo` rulează singur de la 17:00 la 06:30, fără niciun clic: încetinește la momentele de arătat și accelerează după ele. Pașii exacți:

1. API-ul și panoul rulează (pe Mac mini, în Docker): `https://api.andreinita.com/health` răspunde.
2. Din `simulator/`, pe laptop sau pe server:

   ```bash
   uv sync
   FESTFLOW_API_URL=https://api.andreinita.com FESTFLOW_API_TOKEN=… \
     uv run festflow-sim run --scenario seara-demo --publish --reset-api --start
   ```

   `--reset-api` golește întâi seara de pe API, ca panoul să pornească de la zero; fără el, datele rulării de dinainte rămân. Seara pornește imediat, la 72×. Pe server, unde portul 8765 este al containerului `simulator`, adaugă `--port 8766`. Nu porni în același timp și seara din containerul `simulator`: ar trimite și ea la același API.
3. Abia apoi pornește puntea iPhone-urilor (`ios/scripts/iphone-bridge.py`): golirea serii șterge telefoanele virtuale, deci și iPhone-urile înregistrate înainte.
4. Deschide panoul, `https://festflow.andreinita.com`. Camera de control rămâne la `http://127.0.0.1:8765` (sau 8766), dacă vrei să vezi și adevărul din simulare.

Ce se întâmplă, cu timpul real numărat de la pornire, la viteza implicită:

| Ora simulată | Timp real | Viteza | Ce arăți |
| --- | --- | --- | --- |
| 17:00–20:00 | 0:00–2:30 | 72× | Valul de sosiri din ETA, înainte ca telefoanele să ajungă la porți; senzorii de la porți |
| 20:00–20:30 | 2:30–5:30 | 10× | Tragi „Marioneta cu bilet” din Berărie în Arena: vizita din Berărie se închide, iar cea din Arena se confirmă în 12 secunde reale. Apoi iPhone-urile |
| 20:30–21:25 | 5:30–6:15 | 72× | |
| 21:25–21:55 | 6:15–7:30 | 24× | **Rețeaua cade la 21:30, pentru 20 de minute simulate, adică 50 de secunde reale.** Telefoanele virtuale tac, senzorii numără mai departe. La 21:50 cozile offline pleacă și panoul se completează retroactiv |
| 21:55–01:30 | 7:30–10:30 | 72× | 23:15: trafic, cei aflați atunci pe drum (vreo 530 de oameni) întârzie 30 de minute, deci mulți fani A$AP Rocky ajung după 00:00 și prognoza concertului se mută. 23:40: A$AP Rocky întârzie 15 minute; concertele de după el se mută tot cu 15 minute, iar IAN se scurtează la 05:15–06:00. Vârful serii |
| 01:30–06:30 | 10:30–12:35 | 144× | Golirea complexului |

**De ce 20 de minute de cădere.** La 72×, căderea de dinainte (15 minute) ținea 12,5 secunde reale, prea puțin ca să se vadă în panou. Nu poate fi nici mai lungă de 30 de minute simulate: după 30 de minute de tăcere, API-ul închide vizitele fără ieșire (`VISIT_SILENCE_MINUTES`), deci zonele s-ar goli în panou până la revenirea rețelei. Așa că scenariul trece la 24× între 21:25 și 21:55, iar cele 20 de minute țin 50 de secunde reale.

Cu `--speed N`, seara merge cu N× până la prima schimbare din scenariu (20:00); de acolo urmează orele din tabel. Pentru o repetiție rapidă, `--speed 360` ajunge la 20:00 în vreo 30 de secunde. Orice schimbare de viteză, din scenariu sau din pagină, ajunge și la API (`PUT /v1/simulation/clock`), ca ceasul serii să rămână același peste tot. „Repornește” începe din nou seara, oprită, la 17:00.

## Seara agentului

Scenariul `seara-agent` este seara pe care se arată agentul de operațiuni. Dispecerul automat merge tot timpul: el reacționează la ce vede acum (cozi, sosirile din următoarele cinci minute). Agentul lucrează peste el și câștigă prin anticipare, cu 15–30 de minute înainte și peste domenii. Seara are șase momente în care reflexele dispecerului ajung târziu, fiecare vizibil pe hartă și măsurabil în scor. `seara-demo` a rămas neschimbată.

```bash
uv run festflow-sim run --scenario seara-agent --start --port 8766
FESTFLOW_API_URL=… FESTFLOW_API_TOKEN=… uv run festflow-sim run --scenario seara-agent --publish --reset-api --start
uv run festflow-sim score --scenario seara-agent --dispatcher on
```

Nu da `--speed`: scenariul își pune singur viteza de la 17:00. La momentele 1, 2, 3 și 5, unde agentul are ceva de făcut, ceasul trece la 24× cu două minute înainte de primul semn și rămâne așa 50–80 de secunde reale, ca un apel al modelului (vreo 10 secunde reale, adică 4 minute simulate la 24×) să încapă între primul semn și pagubă; restul acestor momente merge la 72×. Momentul 4 începe la 72× și încetinește la 24× doar cât panoul vede scăderea (21:55–22:20). Momentul 6 merge tot la 72×. Toată seara ține 10 minute și 49 de secunde reale.

Setările: 6.000 de oameni din program, dispecerul pornit, 2 oameni de poartă la fiecare poartă, 10 de securitate, culoare de 12 treceri pe minut (scanarea biletului și verificarea bagajului; implicit sunt 25), doi medici la punctele de prim ajutor din Food Corner și Scena Centrală, nu în Arena, cinci puncte de servire la fiecare bar din Berărie și 20, 8 și 20 la cele trei baruri din Arena (cu cele 3 implicite, cozile din Arena trec de 10 minute la fiecare concert mare, deci momentul 3 nu s-ar mai deosebi de restul serii). Cu cele două valuri, seara are 8.700 de oameni.

| # | Momentul | Ora simulată | Timp real de la pornire | Viteza | Ce urmărești | Un răspuns bun |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | `tren`: val de la tren la Acces rapid Est | 18:40–19:25 | 0:34 | 24× (18:38–19:12) | Un tren anunțat la 18:40 aduce 1.200 de oameni între 19:00 și 19:07. Dispecerul îi vede abia cu cinci minute înainte, iar personalul ajunge când coada s-a format | La anunț: 8 oameni de poartă și de securitate la Acces rapid Est și 4 culoare în loc de 2, eliberați la 19:25 |
| 2 | `poarta`: Acces rapid Vest se blochează | 19:45–20:20 | 2:25 | 24× (19:43–20:12) | 1.500 de oameni pentru Oscar ajung la Vest între 19:40 și 19:50; la 19:45 poarta se blochează 12 minute. Coada ocolește și ajunge la Est după 8–14 minute, iar personalul vine după ea | La blocare: 8 oameni și 4 culoare la Acces rapid Est, înainte să ajungă coada |
| 3 | `baruri`: două baruri din Arena, fără personal | 20:40–21:15 | 3:59 | 24× (20:38–21:00) | La schimbul de tură de la 20:40, barurile 10 și 12 din Arena rămân cu câte un singur barman în loc de 20. În 1–3 minute coada trece de 10 minute și oamenii renunță; barurile din Berărie sunt libere. La 21:15 vine tura următoare și cozile se golesc în câteva minute. Dispecerul nu se ocupă de standuri | La primul semn: patru barmani la fiecare dintre cele două baruri, până la 21:15 |
| 4 | `zona`: Muzeul Planetelor pierde public | 21:35–22:25 | 5:18 | 72×, apoi 24× (21:55–22:20) | Muzeul atrage mult mai puțin; pe la 22:10 partea lui din public scade cu peste 35% și panoul îl trece la „Zone de promovat” | La un minut după ce panoul o trece la „Zone de promovat”: o notificare către toată incinta, cu Muzeul Planetelor propus |
| 5 | `medical`: urgență medicală în Arena, fără medic acolo | 22:45–23:20 | 7:02 | 24× (22:43–23:15) | Lil Tecca cântă în Arena (22:25–00:00): peste 1.600 de oameni la 22:45, tot mai mulți spre A$AP Rocky, dar niciun medic. La 23:00, o urgență în Arena cere doi medici. Dispecerul trimite primul medic abia atunci, de la punctul de prim ajutor | Medicul cel mai apropiat așteaptă în Arena; se mută doar medici, nimeni nu e luat de la o poartă |
| 6 | `intarziere`: A$AP Rocky întârzie | 23:40–00:30 | 8:38 | 72× | A$AP Rocky începe la 00:15 în loc de 00:00, iar prognoza concertului se mută | Nimic de făcut în simulator |

Orele sunt și în scenariu, ca listă de citit de program (`[[moments]]`, cu `id`, `title`, `at`, `until`, `text`); ajung în pagină ca `hello.moments` (`PROTOCOL.md`), deci scriptul demo-ului, scorul și backend-ul nu citesc textul. Între două momente sunt cel puțin 20 de minute simulate.

**Viteza**, pe ceasul simulat: 240× până la 18:30 și după 00:30, 24× în ferestrele din tabel, 72× în rest. Suma: 649 de secunde reale (10:49).

**Comparația.** Aceeași seară, rulată de trei ori: fără dispecer, cu dispecerul singur (scenariul așa cum e scris) și cu un răspuns bun scris de mână peste dispecer. Răspunsul scris de mână este un reper pentru ce poate face o comandă dată la timp, nu agentul: folosește doar ce știe un centru de operațiuni în acel moment (anunțul trenului, poarta blocată, citirile cozilor, cine e în tură și unde) și îi eliberează pe toți cei pe care îi fixează, iar barmanii adăugați pleacă la sfârșitul momentului. Este în `tests/test_seara_agent.py`, care arată pentru fiecare moment că problema se vede cu dispecerul singur și că răspunsul bun o reduce clar.

| Cifra | Fără dispecer | Dispecerul singur | Răspunsul scris de mână |
| --- | ---: | ---: | ---: |
| 1. Cea mai lungă așteptare la Acces rapid Est, 18:40–19:25 | 1.098 s | 177 s | 22 s |
| 1. Oameni × minute la coada de la Est, 18:40–19:25 | 11.653 | 2.278 | 261 |
| 2. Cea mai lungă așteptare la Acces rapid Est, 19:45–20:20 | 1.150 s | 500 s | 27 s |
| 2. Oameni × minute la coada de la Est, 19:45–20:20 | 15.446 | 4.112 | 240 |
| 3. Minute cu peste 10 minute de așteptare la barurile 10 și 12, 20:40–21:15 | 34 și 34 | 33 și 34 | 1 și 6 |
| 3. Renunțați la barurile 10 și 12, 20:40–21:15 | 362 | 389 | 11 |
| 3. Cea mai lungă așteptare la un bar din Arena în restul serii (fără 20:40–21:30) | 62 s | 50 s | 72 s |
| 3. Cea mai lungă așteptare la barurile din Berărie, 20:40–21:15 | 56 s | 48 s | 32 s |
| 4. „De promovat” după regula panoului, prima dată | 22:11 | 22:10 | 22:09 |
| 4. „De promovat”, ultima dată până la 22:25 | 22:25 | 22:25 | 22:18 |
| 4. Oameni în Muzeul Planetelor la 22:25 | 105 | 99 | 747 |
| 5. Urgența medicală din Arena: primul medic ajunge după | pierdută | 155 s | 0 s |
| Toată seara: minute în care a lipsit câte un om | 4.174,5 | 367,5 | 307,5 |
| Toată seara: provocări rezolvate / pierdute | 1 / 2 | 3 / 0 | 3 / 0 |
| Toată seara: oameni × minute la intrări (cozi plus ocolul de la poarta blocată) | 45.377,6 | 21.390,1 | 14.662,0 |
| din care la cozile porților | 29.405 | 7.860 | 1.826 |
| din care pe ocolul de la Acces rapid Vest, cât e blocată | 15.972,6 | 13.530,1 | 12.836,0 |

La momentul 4, notificarea de la 22:11 ajunge la 1.838 de telefoane; 217 grupuri (654 de oameni) merg la muzeu, ca vizitatori liberi. Partea care reacționează (35%) este o presupunere a simulării. Cei 650 de oameni în plus din muzeu cer și pază acolo, de aceea minutele în care a lipsit câte un om cresc puțin față de varianta fără notificare. Cifrele sunt pentru sămânța implicită (12); testele le verifică și pe sămânța 31, iar pragurile lor vin din cea mai slabă dintre semințele 12, 5 și 31 (cifrele tuturor sunt în comentariile din `tests/test_seara_agent.py`). Cifrele sunt măsurate cu regulile porții închise din #297: minutele pierdute pe ocol intră în totalul intrărilor și nu depind aproape deloc de răspuns, fiindcă drumul până la cealaltă poartă e același.

**Ce face fiecare parte a răspunsului bun la porți.** Doar culoarele în plus, fără oameni trimiși, aproape nu schimbă nimic la tren (172 s în loc de 177 s): cu mai multe culoare, dispecerul trimite mai puțin personal. La poarta blocată, tot doar culoarele duc așteptarea de la Est de la 500 s la 171 s. Oamenii și culoarele împreună dau 22 s și 27 s.

**Momentul 3 se poate face doar la barul însuși.** În motor, cererea unui stand vine de la oamenii cei mai apropiați de el; cine găsește coadă prea lungă renunță, nu merge la barul vecin. De aceea răspunsul bun pune barmani chiar la cele două baruri, iar la 21:15 îi retrage.

## Seara grea

Scenariul `seara-grea` este seara cu cele mai multe peripeții: șapte acte, șaisprezece necazuri, câte două-trei deodată. Este făcută ca agentul de operațiuni să aibă nevoie de tot ce poate face: fiecare dintre cele zece acțiuni ale lui este răspunsul bun undeva. `seara-agent` rămâne seara scurtă de prezentare; aceasta este proba grea.

```bash
uv run festflow-sim run --scenario seara-grea --start --port 8766
FESTFLOW_API_URL=… FESTFLOW_API_TOKEN=… uv run festflow-sim run --scenario seara-grea --publish --reset-api --start
uv run festflow-sim score --scenario seara-grea --dispatcher on
```

Nu da `--speed`: scenariul își pune singur viteza. Ceasul merge la 24× de la două minute înaintea fiecărui act, 14 minute simulate (35 de secunde reale), la 72× în rest și la 240× înainte de 18:05 și după 00:25. Toată seara ține 9 minute și 47 de secunde reale.

Setările sunt cele din `seara-agent` (6.000 de oameni din program, dispecerul pornit, culoare de 12 treceri pe minut, 2 oameni la fiecare poartă, medicii la punctele de prim ajutor, nu în Arena), cu 8 oameni de securitate în loc de 10: în actele cu două necazuri deodată nu ajung pentru amândouă. Cu valurile și cu mulțimea de la actul 4, seara are 10.800 de oameni.

| # | Actul | Ora simulată | Timp real de la pornire | Ce se întâmplă | Un răspuns bun | Acțiunile agentului |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | `doua-valuri` | 18:10–18:55 | 0:24 | Un tren cu 1.200 de oameni spre Acces rapid Est (18:30–18:37) și, anunțate zece minute mai târziu, autocare cu 900 spre Acces rapid Vest (18:35–18:43). Personalul liber nu ajunge pentru amândouă porțile la maximum | 5 oameni și 4 culoare la Est, 4 oameni și 4 culoare la Vest; toți eliberați la 18:55 | `move_staff`, `set_gate_lanes`, `release_staff` |
| 2 | `poarta-uitata` | 19:05–19:45 | 1:33 | Acces rapid Est rămâne închis după o verificare, exact când sosesc 900 de oameni pentru Killa Fonic. Nu este o defecțiune, dar nimeni nu îl deschide până la 19:40; oamenii ocolesc spre Vest. La 19:12, un conflict la Food Corner cere trei oameni de securitate | Poarta se deschide după un minut | `set_gate_open` |
| 3 | `baruri` | 20:00–20:40 | 2:42 | Schimbul de tură dinaintea lui Oscar: barurile 10 și 12 din Arena rămân cu câte un barman, iar barul 11 rămâne închis, până la 20:35 | Barul 11 se deschide; barurile cu peste 10 minute de așteptare primesc câte patru barmani, retrași la 20:35 | `set_stand_open`, `set_stand_servers` |
| 4 | `beraria-inchisa` | 20:50–21:30 | 3:47 | Berăria rămâne închisă după curățenie, în pauza dinaintea lui NAV, până la 21:25. La 20:58, o urgență medicală în Parcul de Distracții; la 21:02, 800 de oameni pornesc spre Scena Centrală | Berăria se deschide după un minut; trei oameni de securitate ajung la Scena Centrală înaintea mulțimii | `set_zone_closed`, `move_staff`, `release_staff` |
| 5 | `parc-blocat` | 21:40–22:20 | 4:52 | Bariera de pe singura alee spre Parcul de Distracții rămâne pusă până la 22:15: cine e înăuntru nu mai iese și nimeni nu mai intră. Muzeul Planetelor pierde public de la 21:20 și ajunge la „Zone de promovat” | Aleea se deschide după un minut; la 21:58, o notificare către toată incinta propune Muzeul Planetelor | `set_path_closed`, `notify_visitors` |
| 6 | `fara-medic` | 22:40–23:20 | 6:05 | Lil Tecca umple Arena, unde nu este niciun medic. La 22:50, un sfert dintre oamenii de securitate ies din tură; la 23:00, o urgență medicală în Arena cere doi medici | Medicul cel mai apropiat așteaptă în Arena de la 22:41 | `move_staff`, `release_staff` |
| 7 | `dispecer-cazut` | 23:30–00:20 | 7:10 | Dispecerul automat se oprește și nu mai pornește singur. La 23:32 se anunță ultimul tren, 1.000 de oameni spre Acces rapid Vest (23:42–23:50); la 23:40 A$AP Rocky întârzie 15 minute; la 23:48, un conflict în Arena cere doi oameni de securitate | Dispecerul este repornit după un minut; 6 oameni și 4 culoare la Vest, eliberați la 00:10 | `set_dispatcher`, `move_staff`, `set_gate_lanes`, `release_staff` |

Fiecare necaz se vede în tabloul pe care îl primește agentul: valurile anunțate și conflictele ca incidente, poarta, barul, zona și aleea ca închise fără niciun incident pe ele, barurile prin citirile cozilor, dispecerul prin comutatorul lui.

**Comparația.** Aceeași seară, rulată de trei ori: fără dispecer, cu dispecerul singur (scenariul așa cum e scris, deci fără dispecer după 23:30) și cu un răspuns bun scris de mână peste dispecer, la un minut după primul semn al fiecărui necaz. Răspunsul scris de mână este un reper, nu agentul: 24 de comenzi, cu toate cele zece feluri de acțiune, date doar din ce arată tabloul în acel moment. Este în `tests/test_seara_grea.py`.

| Cifra | Fără dispecer | Dispecerul singur | Răspunsul scris de mână |
| --- | ---: | ---: | ---: |
| 1. Oameni × minute la cozile celor două porți, 18:10–18:55 | 20.099 | 11.551 | 3.463 |
| 1. Cea mai lungă așteptare la Est și la Vest | 1.145 s și 739 s | 314 s și 895 s | 206 s și 130 s |
| 2. Minute cu Acces rapid Est închis, 19:05–19:45 | 35 | 35 | 1 |
| 2. Oameni × minute pe ocolul spre Vest | 11.700,0 | 11.614,8 | 970,1 |
| 3. Renunțați la barurile 10 și 12, 20:00–20:40 | 352 | 374 | 22 |
| 3. Serviți la barul 11, 20:00–20:40 | 26 | 16 | 132 |
| 4. Oameni în Berărie la 21:10 | 45 | 80 | 248 |
| 4. Mulțimea spre Scena Centrală | pierdută | pierdută | rezolvată în 420 s |
| 5. Oameni în Parcul de Distracții la 21:45 și la 22:10 | 382 și 382 | 433 și 433 | 423 și 348 |
| 5. Oameni în Muzeul Planetelor la 22:15 | 127 | 86 | 835 |
| 6. Urgența medicală din Arena: primul medic ajunge după | pierdută | 171 s | 0 s |
| 7. Dispecerul la 00:20 | oprit | oprit | pornit |
| 7. Cea mai lungă așteptare la Acces rapid Vest, 23:30–00:20 | 872 s | 1.322 s | 72 s |
| 7. Ultimul tren și conflictul din Arena | pierdute | pierdute | rezolvate |
| Toată seara: provocări rezolvate / pierdute | 0 / 9 | 4 / 5 | 8 / 1 |
| Toată seara: minute în care a lipsit câte un om | 5.469,0 | 1.701,0 | 939,0 |
| Toată seara: oameni × minute la intrări (cozi plus ocol) | 44.811,0 | 38.069,8 | 7.709,1 |
| Toată seara: renunțați la standuri | 11.083 | 10.920 | 10.371 |

Cifrele sunt pentru sămânța implicită (12). Testele le verifică și pe sămânța 31, iar pragurile lor vin din cea mai slabă dintre semințele 12, 5 și 31; pe toate trei, dispecerul singur rezolvă 4 provocări din 9, iar răspunsul scris de mână 8.

**Necazul pe care nu îl câștigă nimeni** este tura redusă de la 22:50: posturile cer mai mulți oameni decât au rămas, orice s-ar ordona. Este acolo ca să îngreuneze actele 6 și 7, nu ca probă pentru agent.

**Ce nu măsoară încă seara.** O acțiune greșită (o zonă redeschisă în timpul unei evacuări, o poartă golită de personal) nu este pedepsită separat de scor; se vede doar prin cozi și posturi descoperite. La actul 7, cu dispecerul singur așteptarea la Vest este mai lungă decât fără dispecer deloc: oamenii mutați de dispecer până la 23:30 rămân unde i-a lăsat. Partea de 35% care urmează o notificare este o presupunere a simulării.

## Ce poți face din camera de control

- **Rulezi configurații diferite.** Alegi un scenariu și apeși „Repornește”; în același dialog schimbi populația, ponderile, sămânța și personalul. Scenariile sunt fișiere în `scenarios/`.
- **Schimbi setările din mers.** Viteza de mers, durata șederilor, atracția fiecărui fel de zonă, debitul porților, eroarea GPS și regulile telefonului se aplică imediat.
- **Conduci timpul.** Pauză, viteze de la 1× la 720×, pași de un minut sau de zece.
- **Treci în mod manual.** Scenariul nu mai aduce oameni și incidente; cei de pe hartă își continuă seara, iar tu adaugi ce vrei.
- **Adaugi valuri de oameni** la o poartă sau direct într-un punct, cu pondere de bilete și de aplicație, destinație și durată de ședere. Un val la o poartă poate fi anunțat dinainte (`lead_s`): sosește peste timpul dat. Până atunci, doar cei cu bilet și aplicație trimit `approach`, și doar pentru inelele de distanță pe care le mai au în față (cel mai apropiat este la vreo opt minute de poartă), deci un val anunțat cu mai puțin de opt minute poate să nu trimită niciunul.
- **Intervii pe hartă.** Închizi și deschizi porți, zone și alei, schimbi capacități și culoare, trimiți oameni dintr-o regiune într-o zonă, îi scoți din incintă sau îi lași din nou să decidă singuri.
- **Tragi o marionetă** cu mouse-ul și vezi vizitele ei închizându-se și deschizându-se.
- **Lași un iPhone real să meargă singur.** Selectezi marcajul telefonului și pornești comutatorul „Merge singur” din fila „Detalii”: marcajul pleacă pe alei și se oprește în zone, după favoriții aleși în aplicație. Cât merge singur are un inel verde care se rotește, iar inspectorul arată unde merge și până când stă. Dacă îl tragi cu mouse-ul, rămâne unde l-ai lăsat, comutatorul trece pe oprit și inspectorul spune de ce. Comutatorul apare doar la telefoanele reale; timpul real minim al unei opriri este setarea „Oprirea minimă a unui telefon real care merge singur”.
- **Muți personalul.** Personalul ajuns la o poartă îi dă culoare în plus, deci coada scade.
- **Pornești dispecerul automat și îi dai provocări:** o urgență medicală, un val la o poartă, personal mai puțin. El mută personalul și spune de ce; tu vezi ce a rămas descoperit.
- **Injectezi incidente:** rețea căzută, artist întârziat, evacuarea unei zone, trafic care îi întârzie pe cei aflați pe drum.
- **Vezi harta detaliată:** cele 177 de puncte de interes din `map/` (standuri, toalete, activări ale partenerilor) ajung în pagină odată cu harta. Oamenii din simulare nu merg la ele; cozile de la standuri se calculează din mulțimea din jurul lor.
- **Urmărești senzorii din toată incinta,** în fila „Senzori”: cozile de la baruri, standurile de mâncare, toalete și magazine, interesul pentru activările partenerilor și pentru atracții, intrările și ieșirile numărate la porți. Un stand se poate închide, iar numărul celor serviți deodată se poate schimba; un clic pe rând îl arată pe hartă.
- **Vezi cozile pe hartă.** Fiecare stand cu oameni la rând are o etichetă cu numărul lor: neutră sub 5 minute de așteptare, galbenă între 5 și 10, roșie peste 10. Cu harta apropiată, coada se vede om cu om, sub stand, iar un grup de standuri arată suma cozilor lui. Cu toată harta în ecran apar doar cozile de cel puțin 5 oameni. Un clic pe stand deschide deasupra lui o fereastră cu numărul de persoane de la coadă, așteptarea estimată, punctele de servire și coada desenată om cu om, fiecare colorat după cât mai are el de așteptat. Fereastra merge și în vederea doar cu harta (`?doar-harta=1`), fără butoane. Stratul se oprește din „Straturi”, „Cozi la porți și la standuri”.
- **Vezi ce vede senzorul de la stand.** Fereastra cozii are a doua filă, „Ce vede senzorul”: radarul unității văzut de sus, cu cel mult trei oameni, conul laserului cu distanța măsurată și zona numărată, ca în fila „Senzori” din aplicația senzorului (`sensors/ios/`). Capul cozii se construiește în pagină (`ui/unitview.js`) din coada standului, după scena `BarQueue` din `sensors/simulate.py`: omul de la tejghea pleacă în ritmul standului, ceilalți fac un pas, iar radarul îi pierde pe unii dintre cei care stau pe loc. Scena merge în timp simulat, deci se oprește odată cu ceasul. Fila aleasă se păstrează de la un stand la altul.
- **Inspectezi orice:** un om (starea, planul, favoriții, drumul, ce crede telefonul lui, istoricul), un grup, un val, o zonă, o poartă, o alee sau o regiune desenată cu Shift și tragere.

Protocolul dintre pagină și motor este în [`PROTOCOL.md`](PROTOCOL.md).

## Cum funcționează motorul

Codul este în `src/festflow_sim/engine/`.

| Fișier | Ce ține |
| --- | --- |
| `world.py` | Harta, așa cum îi trebuie motorului: graful de alei, locurile din zone, geometrie rapidă, rute |
| `core.py` | Seara: sosiri, cozi la porți, mers, decizii, personal, marionete, incidente, comenzi |
| `phones.py` | Ce ar raporta telefoanele: poziții cu eroare, regulile de vizită, evenimentele din contract |
| `observe.py` | Ce citește camera de control: cadre, stare, inspecție, serii și verificările de consistență |
| `queues.py` | Senzorii de coadă: câte unul la fiecare stand la care se stă la rând sau lumea se oprește |
| `autowalk.py` | Mersul automat al unui telefon real: marcajul lui merge singur prin festival, ca un vizitator |
| `settings.py`, `scenario.py` | Setările cu limitele lor; scenariile și programul |

Câteva lucruri de știut:

- **Fără pași de timp.** Motorul sare de la un eveniment la altul: un om termină o bucată de drum, o ședere se încheie, o poartă lasă pe cineva să treacă. Poziția dintre două evenimente este o linie dreaptă în timp. Aceeași sămânță și aceleași comenzi la aceleași ore simulate dau aceeași seară, la orice viteză de redare.
- **Oamenii merg doar pe alei.** Fiecare are un decalaj lateral propriu, în lățimea aleii. În zone se intră și se iese doar prin nodurile de intrare; înăuntru oamenii stau în locuri și se mai mută.
- **Grupurile decid, membrii merg.** Fiecare vizitator ține de un grup, adesea de unul singur. Cei cu bilet merg în Arena la favoriții lor, cu un avans; între concerte și pe promenadă aleg după atracția zonelor și după distanță.
- **Aglomerația contează.** Pe o alee plină se merge mai încet (curba lui Weidmann), iar rutele o ocolesc. Zonele pline sau închise întorc oamenii din drum.
- **Adevărul și măsurătoarea sunt separate.** Motorul știe unde este fiecare om. Telefoanele văd o poziție cu eroare de 5–15 m la fiecare 15 secunde și aplică regulile aplicației: vizită confirmată după 2 minute continue, ieșire după două poziții consecutive în afară, poziții cu precizie peste 50 m ignorate, un punct de locație la 1–2 minute. Doar cei cu aplicația trimit evenimente; senzorii de la porți îi numără pe toți.
- **Rețeaua căzută.** În timpul unei căderi simulate, evenimentele telefoanelor așteaptă în coada offline a motorului și pleacă în ordine când rețeaua revine, exact la secunda simulată. Senzorii trimit în continuare.
- **Publicarea nu schimbă seara.** Id-urile evenimentelor vin dintr-un generator separat de cel al deciziilor, deci seara este aceeași cu sau fără `--publish` și la orice ritm al senzorilor.
- **Ceasul.** Timpul simulat pornește la 17:00 (14:00 UTC), cu o oră înainte de primul concert. Complexul se închide la 06:00, iar rularea se oprește la 06:30.

### Dispecerul automat și provocările

Codul este în `engine/dispatch.py`. Totul se întâmplă pe o grilă de 30 de secunde simulate, deci rezultatul nu depinde de viteza de redare.

**Nevoile** se calculează mereu, și cu dispecerul oprit, ca să se vadă ce lipsește:

| Unde | De câți oameni e nevoie |
| --- | --- |
| Poartă deschisă | Câte culoare trebuie ca așteptarea celor de la coadă să nu treacă de țintă și ca poarta să țină pasul cu sosirile, cele din ultimele cinci minute și cele așteptate în următoarele cinci (fără grupurile care nu vor veni); cel puțin minimul din setări |
| Poartă închisă cu coadă | În scor: cât ar cere dacă s-ar redeschide acum, cu culoarele din clipa închiderii, cel puțin minimul din setări („Poartă închisă cu coadă la …”). Închiderea unei porți nu face să dispară nici oamenii de la coada ei, nici personalul de care au nevoie. Dispecerul ține totuși acolo doar minimul: o poartă închisă nu servește pe nimeni. Închisă și fără coadă: nimic |
| Zonă | Un om de securitate la un număr de vizitatori (implicit 600), de la jumătatea acestui număr în sus; încă doi la o evacuare |
| Alee | Un steward de la 1,2 oameni pe metru pătrat, doi de la dublu. Un steward ajuns pe alee mărește viteza de mers cu un sfert, doi cu jumătate. Contează și cine stă de mână într-un punct al aleii, cât timp aleea are nevoie de stewarzi; după aceea rămâne unde a fost pus |
| Incident | Câți medici sau oameni de securitate cere provocarea |

**Dispecerul**, când este pornit (`dispatcher` din setări), acoperă nevoile în ordinea gravității:

1. Alege întâi după rol (la poartă: personal de poartă, apoi securitate; în zone și pe alei: securitate, apoi poartă; la urgențe medicale: doar medici), apoi pe cel care ajunge cel mai repede pe jos. Nu trimite pe cineva care nu are cum să ajungă.
2. Nu ia de la un post ceea ce îi trebuie acelui post. Singura excepție: un incident poate lua un om de la o acoperire clar mai puțin gravă. De la o poartă cu așteptarea peste țintă nu ia pe nimeni, nici pentru un incident.
3. Cine a ajuns la un post rămâne acolo un timp minim (implicit 5 minute), iar un post își păstrează oamenii până când nevoia scade vizibil, nu la prima fluctuație. Așa nimeni nu face naveta.
4. Când nevoia dispare, omul se întoarce la postul lui de bază sau la patrulare.
5. Pe cei trimiși de mână nu îi mută până nu sunt eliberați.
6. Când sunt mai multe incidente deodată, fiecare primește primul om înainte ca vreunul să îl primească pe al doilea; un incident fără nimeni poate lua un om de la unul care are cel puțin doi.
7. Un om acoperă un singur lucru: cine răspunde la un incident de lângă o poartă nu este numărat și ca un culoar al ei; după incident redevine culoar, chiar dacă poarta este postul lui de bază.

Fiecare mutare apare în jurnal cu motivul ei, de exemplu „Trimit Securitate 4 (patrulare) la Val așteptat la Acces rapid Vest: coadă 96, așteptare 1,3 min, sosiri 27/min, așteptate 273/min”.

**Provocările** se pornesc din pagină sau dintr-un scenariu și se încheie cu „rezolvată” sau „pierdută”: urgență medicală, incident de securitate, val la o poartă, mulțime spre o zonă, personal redus, poartă blocată. Regulile fiecăreia sunt în `PROTOCOL.md`. Un incident nu rămâne deschis la nesfârșit: dacă nu ajunge nimeni până la termen, sau dacă cei care lucrau la el pleacă și nu mai vine nimeni în același termen, este pierdut; la sfârșitul serii, tot ce a rămas deschis este pierdut. Scenariul „Seară cu provocări” pornește dispecerul și îi dă șapte la ore fixe.

**Scorul** arată cât de bine merge: partea de nevoi acoperite, minutele în care a lipsit câte un om, cea mai lungă așteptare la o poartă, minutele pierdute de cei trimiși spre altă intrare, provocările rezolvate și pierdute, timpul mediu de răspuns. Închiderea unei porți nu mai ascunde oamenii afectați:

- **Așteptarea la o poartă** este coada împărțită la debit. La o poartă închisă cu coadă este cât stau oamenii deja la poarta închisă (de când s-a închis sau, dacă coada s-a format mai târziu, de atunci) plus cât ar dura coada dacă poarta s-ar redeschide acum, la debitul din clipa închiderii (culoarele sau oamenii adăugați la o poartă închisă nu o scurtează). Asta intră în „cea mai lungă așteptare la o poartă” și în `wait_s` din tabelul porților.
- **Minutele celor trimiși spre altă intrare** (`gate_diverted_person_minutes`): cine stă la coada unei intrări care se închide, sau ajunge la ea cât e închisă, merge 8–14 minute până la cealaltă. Minutele acestea, înmulțite cu numărul de oameni, se adună în scor; până acum nu apăreau nicăieri, pentru că oamenii erau din nou „pe drum”.
- **Poarta blocată** (provocarea) se judecă după toate celelalte intrări, deschise sau închise de mână: închiderea porții blocate este provocarea însăși, dar a celeilalte nu ascunde pe nimeni.
- **Valul la o poartă** (provocarea) este despre oamenii lui: cât poarta lui e închisă, se judecă cea mai lungă așteptare la intrări, iar valul nu este „rezolvat” cât timp cineva din el e încă afară.
- **Oameni × minute la intrări** (`gates.queue_person_minutes` din `festflow-sim score`) cuprind și minutele pierdute pe drumul ocolit: pentru vizitator, ocolul unei porți închise este timp pierdut la intrare, ca statul la coadă. Partea aceasta apare și separat, ca `gates.diverted_person_minutes`.
- **Cea mai lungă așteptare poate ieși mai mică cu o poartă închisă.** Un val care face drumul ocolit sosește mai rar la cealaltă intrare, deci coada de acolo poate fi mai scurtă decât ar fi fost la poarta închisă. Pe terenul gol, un val de 2.500 de oameni a avut 953 s fără închidere și 738 s cu poarta lui închisă; minutele-om lipsă au fost 163,0, respectiv 162,5. În oameni × minute la intrări se vede însă costul: 20.967 față de 42.487.

Numerele din textele dispecerului (jurnal, nevoi, provocări) au virgulă zecimală.

### Ordine pentru personal

Camera de control mută oamenii unul câte unul. Agentul de operațiuni nu vede oameni, ci roluri și numere: „doi oameni de poartă la Acces rapid Vest”. Pentru el sunt două comenzi ale motorului, în `engine/orders.py`: `staff_send` (rol, număr, destinație, opțional de unde) și `staff_free` (ordinul). Coada de comenzi le cheamă pentru `move_staff` și `release_staff`.

- **Cine poate fi luat.** Fără plecare, doar oamenii liberi: nefixați, fără provocare, în patrulare sau ajunși la un post peste ce cere nevoia lui. Este aceeași regulă care dă `staff_pool.free` din tabloul operațional și `staffing.free` din camera de control; un test le compară pe toată seara. Cu plecare, doar cei cu postul acolo: întâi cei nefixați, apoi cei ținuți de un ordin mai vechi. Cei fixați de mână nu se iau, iar dintr-o poartă cu așteptarea peste țintă nu pleacă nimeni.
- **Cine pleacă.** Cei care ajung cel mai repede, apoi id-ul cel mai mic. Niciun număr la întâmplare: o seară fără ordine este aceeași ca înainte, iar aceleași ordine la aceleași ore dau aceeași seară.
- **Totul sau nimic.** Un ordin refuzat nu schimbă nimic; refuzul are un cod stabil și un text fără numele vreunui om.
- **Unde.** O poartă, o zonă, o alee sau o provocare la care se răspunde cu oameni. Un medic poate fi trimis să aștepte într-o zonă: nu acoperă nicio nevoie acolo, dar este aproape când se întâmplă ceva (momentul `medical` din `seara-agent`).
- **Când se termină.** La `staff_free`, la sfârșitul provocării la care i-a trimis ordinul, când omul iese din tură, când camera de control îl mută sau îl eliberează de mână și la sfârșitul serii.

Câmpurile, răspunsurile și codurile de refuz sunt în `PROTOCOL.md`, „Ordine pentru personal”.

### Notificări către vizitatori

Agentul poate anunța vizitatorii: „Muzeul Planetelor este liber acum”, „barurile din Berărie sunt libere”. Comanda motorului este `notify` (`engine/notify.py`); coada de comenzi o cheamă pentru `notify_visitors`.

- **Ajunge doar la telefoanele cu aplicația** din locul ales: o zonă, raza unui stand, o intrare, o regiune sau toată incinta.
- **Cu o zonă propusă**, o parte dintre grupurile atinse merg acolo, ca oameni liberi. Partea implicită este 35%: o presupunere a simulării, nu o cifră măsurată.
- **Nu pleacă** cei dirijați de mână, cei care pleacă acasă, cei pe care zona nu îi primește și fanii al căror concert cântă acum sau începe în cel mult 30 de minute.
- **Alegerea** se trage dintr-un generator al notificărilor, separat de al serii: o seară fără notificări este aceeași ca înainte, iar aceeași notificare la aceeași oră dă aceeași seară.
- **Ce lipsește:** propunerea unei alte intrări (mutarea oamenilor între porți) și scurtarea pe loc a cozilor de la standurile din locul părăsit. Acesta este răspunsul la momentul `zona` din `seara-agent`, verificat în `tests/test_seara_agent.py`.

Câmpurile și refuzurile sunt în `PROTOCOL.md`, „Notificări către vizitatori”.

### Zonele de apropiere

Pe drum, telefoanele cu bilet trimit `approach` la fiecare inel de distanță (5, 4, 3, 2 și 1 km). Cu setarea `approach_zones` pornită, numesc și zona de apropiere prin care trec, în `approach_zone_id`, deci backendul află spre ce intrare vine fiecare (`map/README.md`, „Zonele de apropiere”).

- **Unde este un om de pe drum.** Motorul nu ține o poziție în afara incintei, doar distanța până la poarta grupului. O zonă este deci bucata de drum dintre cel mai apropiat și cel mai depărtat metru al ei față de poartă: 360–904 m și 30–335 m la Vest, 378–941 m și 70–353 m la Est.
- **Când pleacă evenimentul.** O singură dată pe zonă și pe telefon, la 20 m în interiorul zonei, cu distanța și timpul de drum din acel moment. Un grup care pornește din interiorul zonei depărtate o numește de unde pornește. Inelele se trec în afara oricărei zone (zonele se opresc înainte de 1 km), deci un eveniment de inel nu poartă niciodată zonă.
- **Cine le numește.** 80% dintre grupuri vin pe un drum cu zone; restul rămân doar pe inele, ca un telefon cu precizie slabă sau venit pe alt drum. Partea de 80% este o presupunere a simulării.
- **Nu schimbă seara.** Tragerile vin dintr-un generator separat: cu setarea pornită sau oprită, seara este aceeași om cu om, doar cu evenimente `approach` în plus (pe `seara-provocari`, 3.937 în loc de 2.820 până la 21:00).
- **Unde este pornită.** În `seara-agent`, `seara-grea`, `seara-demo`, `seara-plina` și `seara-provocari`. Seara de aur (`seara-mica`) o ține oprită, deci fluxul ei de aur nu s-a schimbat.
- **Ce lipsește:** un grup trimis la altă poartă după ce a numit o zonă (poartă închisă) nu își corectează zona; backendul îl vede intrând pe cealaltă poartă.

### Senzorii din incintă

Unitatea reală din `sensors/` are două moduri, iar simulatorul le are pe amândouă, ca senzori virtuali:

| Mod | Unde | Ce numără | Ajunge la API |
| --- | --- | --- | --- |
| Poartă | La fiecare poartă din hartă (3 pe harta demo) | Trecerile, cu sensul lor: intrări și ieșiri | Da, ca citiri (`POST /v1/sensor-readings`) |
| Coadă | La fiecare bar, stand de mâncare, grup de toalete, magazin, activare și atracție (152 pe harta demo) | Oamenii de la rând, cei serviți, cei care au renunțat și așteptarea estimată | Nu încă: contractul nu are o citire de coadă |

Un senzor nou nu se declară nicăieri: orice punct de interes din `map/` cu una dintre cele șase categorii (`KINDS` din `engine/queues.py`) primește unul, cu id-ul `senzor-<id-ul punctului>`. O hartă cu sute de standuri are sute de senzori.

Cum se formează o coadă (codul este în `engine/queues.py`):

1. La fiecare 30 de secunde simulate, fiecare vizitator din incintă este numărat la cel mai apropiat stand din fiecare categorie, dacă are unul în rază (45 m la baruri și mâncare, 120 m la toalete, 40 m la magazine și la activări, 50 m la atracții).
2. Sosirile standului se trag din acești oameni: câți sunt, cât de des merge un om la un asemenea stand (0,9 băuturi pe oră, 0,45 mese, 0,35 drumuri la toaletă, 0,25 cumpărături la un magazin, 0,5 opriri la o activare, 0,3 la o atracție), profilul orei (mâncarea are vârf la 19–21, băuturile după 23, magazinele la 22–23, înainte de headliner, activările la începutul serii), atracția proprie a standului și setarea „Cerere la standuri”.
3. Standul servește câțiva oameni deodată, fiecare într-un timp fix (un bar: 3 oameni, 40 de secunde fiecare; un magazin: 2 oameni, câte un minut). Așteptarea afișată este coada × timpul de servire ÷ câți sunt serviți deodată, ca la unitatea reală.
4. Cine găsește o așteptare mai lungă decât răbdarea lui (10 minute la un bar, 11 la un magazin, 12 la mâncare) de cele mai multe ori renunță: la o așteptare dublă, mai rămâne unul din patru.
5. După ora închiderii nu mai vine nimeni, iar cozile se golesc. Un stand închis de operator sau aflat într-o zonă închisă își pierde coada.

Pentru activări și atracții, cifra de urmărit este interesul: câți oameni s-au oprit în ultimele 30 de minute, lângă câți se află în apropiere.

De știut:

- **Cozile sunt un strat peste seară.** Oamenii de pe hartă nu merg la stand și nu stau la rând; cozile doar se trag din mulțimea din jur. De aceea au generatorul lor de numere: aceeași sămânță dă aceeași seară cu sau fără ele, iar seara de aur nu se schimbă.
- **Cifrele sunt presupuneri pentru simulare,** nu măsurători: ritmurile, timpii de servire și răbdarea sunt alese ca să dea cozi credibile pe harta demo, cu 6.000 de oameni. În „Seară plină” (15.000) barurile de lângă Arena sunt copleșite și mulți renunță.
- **Nu se trimit la API.** Până când contractul primește o citire de coadă (issue #29), cifrele se văd doar în camera de control.

### Telefonul real care merge singur

Un iPhone real, listat de API, este în simulator doar un marcaj: nu este om, nu are telefon simulat, iar simulatorul nu trimite niciun eveniment pentru el. Până acum se mișca numai tras cu mouse-ul. Cu mersul automat pornit, motorul îl trage el: alege ținta, iar evenimentele pleacă în continuare de la telefon. Recapitularea din aplicație are nevoie de o seară întreagă de date, iar așa nu mai trebuie să stea un om să plimbe telefonul.

| | Regula |
| --- | --- |
| Pornire | Oprit implicit. Se pornește pe fiecare telefon în parte, cu comutatorul „Merge singur” din camera de control (comanda `puppet`, acțiunea `auto`) |
| Ținte | Ca un vizitator: după artiștii favoriți și oră, cu opriri la bar, la mâncare, la atracții și la scenă. Folosește chiar codul de decizie al vizitatorilor |
| Favoriți | `Engine.autowalk_favorites(id, [artist_id, …])`. Cu cel puțin un favorit din programul serii, telefonul este tratat ca telefon cu bilet; fără, rămâne în zonele cu acces liber |
| Mers | Doar pe alei, cu viteză de pieton. În zonă se oprește în treimea de locuri cea mai depărtată de margine |
| Opriri | Cât ale unui vizitator, dar cel puțin cât îi trebuie telefonului adevărat să confirme vizita: 2 minute pe ceasul serii și un timp real, setarea „Oprirea minimă a unui telefon real care merge singur” (implicit 20 s). La 72×, asta înseamnă cel puțin 24 de minute simulate |
| Favorit aproape | Dacă până la plecarea spre favorit nu mai încape o oprire întreagă, telefonul se plimbă pe promenadă în loc să intre într-o zonă |
| Poarta unei zone | Nu stă la coadă. Așteaptă la poartă cât ar dura oamenii din față, cel mult 5 minute |
| Tras cu mouse-ul | Mersul automat se oprește pentru acel telefon și pornește din nou doar la cerere |
| Sfârșitul serii | Rămâne până aproape de închidere, merge la o ieșire și se oprește acolo |

Mulțimea nu observă telefonul. Marcajul nu este numărat nicăieri (zone, alei, cozi, senzori), iar toate tragerile la sorți vin dintr-un generator propriu, pornit din `device_id`. `tests/test_autowalk.py` arată că seara mulțimii este identică, eveniment cu eveniment, cu telefonul mergând sau stând, și că același telefon face același drum la fiecare rulare.

Viteza de redare contează doar pentru opririle telefonului: serverul i-o dă motorului cu `set_playback_speed`.

Cu `--publish`, mersul ajunge la telefonul adevărat și folosește favoriții lui:

- **Ținte spre punte.** Locul în care a ajuns marcajul pleacă spre API pe același drum ca o mutare cu mouse-ul (`POST /v1/simulation/puppets/{device_id}/move`), de unde îl ia puntea de pe Mac. Pleacă cel mult o țintă la 2 secunde reale pentru fiecare telefon, cât de des citește și puntea, și numai ținta cea mai nouă; un telefon care stă pe loc nu mai trimite nimic. Ținta trimisă de simulator și citită înapoi din `GET /v1/simulation/puppets` nu este o mutare nouă și nu oprește mersul.
- **O mână oprește mersul.** O mutare făcută în panoul web sau în camera de control oprește mersul automat al acelui telefon.
- **Favoriți din API.** Simulatorul citește `GET /v1/devices/{device_id}/events/{event_id}/preferences` când apare telefonul și apoi o dată pe minut real, deci un artist ales în aplicație se vede în traseu în cel mult un minut. Un răspuns 404 înseamnă „niciun favorit”; la orice altă eroare rămâne ce se știa, iar simularea nu așteaptă răspunsul.
- **Simulatorul tot nu vorbește în numele telefonului.** Nu îl înregistrează și nu trimite evenimente de locație pentru el.

Fără `--publish`, sau cât API-ul nu răspunde, mersul continuă doar pe harta simulatorului și nu se strânge nicio coadă de ținte vechi.

### Verificările de consistență

La fiecare secundă reală, motorul își compară evidențele între ele și cu geometria. Rezultatul apare în colțul paginii; orice verificare picată este un defect al motorului și intră și în jurnal.

| Verificare | Ce compară |
| --- | --- |
| `conservation` | Toți oamenii sunt undeva: pe drum, la coadă, înăuntru, plecați sau neveniți |
| `gates` | Câți sunt înăuntru = intrări minus ieșiri pe la porțile complexului, plus cei apăruți direct |
| `presence` | Contoarele globale = oamenii de pe hartă |
| `zones` | Contorul fiecărei zone = oamenii aflați în ea |
| `paths` | Contorul fiecărei alei = oamenii de pe ea |
| `geometry` | Poziția fiecărui om cade în zona în care îl ține evidența; nimeni dinăuntru nu e în afara perimetrului |
| `queues` | Cozile porților = oamenii cu starea „la coadă” |
| `sensors` | Citirile trimise plus fereastra curentă = trecerile prin fiecare poartă |
| `phone_events` | Fiecare intrare trimisă de un telefon are o ieșire sau o vizită încă deschisă |
| `liveness` | Fiecare om de pe hartă are un pas următor programat |
| `clock` | Niciun eveniment nu a rămas în urma ceasului |
| `staffing` | Personalul fiecărei porți și stewarzii fiecărei alei = oamenii aflați la acele posturi; fiecare om care răspunde la o provocare ține de una încă deschisă și nu este numărat și ca un culoar; nicio provocare nu are mai mulți oameni decât cere |
| `stand_queues` | La fiecare stand, cei veniți = cei serviți + cei care au renunțat + cei de la coadă |
| `capacity` | Avertisment: nicio zonă peste capacitate |

## Scenarii și program

- `scenarios/*.toml`: numele, descrierea, setările schimbate față de cele implicite și incidentele programate (`at`, ora locală). Un fișier nou apare singur în lista din pagină.
- Un scenariu poate da și comenzi obișnuite de operator la ore fixe, cu `kind = "command"` și `cmd`: `gate`, `zone`, `path`, `stand`, `wave`, `staff` sau `set`, cu câmpurile din `PROTOCOL.md` (un punct se scrie `point = [x, y]`, pentru că `at` este ora). De exemplu, atracția unei zone scade la 21:30 și revine la 22:15:

  ```toml
  [[incidents]]
  at = "21:30"
  kind = "command"
  cmd = "zone"
  id = "muzeul-planetelor"
  pull = 0.2
  ```

  Comanda face exact ce ar face din pagină, dar ține de scenariu: nu intră în istoricul comenzilor operatorului, nu rulează în modul manual, iar una refuzată apare în jurnal fără să oprească seara. Un `cmd` care nu e în listă oprește încărcarea scenariului.
- **Un artist întârziat** (`artist_delay`) își mută concertul și își păstrează durata. Concertele de după el se mută doar cât să nu se suprapună, fără pauză adăugată, deci o pauză din program înghite întârzierea. Niciun concert nu trece de închidere (06:00): ultimul se scurtează. O întârziere care ar lăsa un concert cu mai puțin de 10 minute (sau mai puțin decât dura, dacă era mai scurt) este refuzată și nu schimbă nimic.
- Un scenariu poate schimba viteza pe ceasul simulat, cu `[[clock]]`: `at` (ora locală) și `speed` (0,1–3600). Rularea se oprește exact la ora respectivă, trece la noua viteză, o trimite la API și o notează în jurnal. Schimbările se aplică și în modul manual și înlocuiesc viteza aleasă de mână până atunci.
- Un scenariu poate numi momentele de urmărit, cu `[[moments]]`: `id`, `title`, `text` (o propoziție), `at` (când apare primul semn) și `until` (când s-a încheiat), ore locale. Se verifică la încărcare: doar cheile de mai sus, id-uri diferite, ore în seara simulată (17:00–06:30), `at` înainte de `until`, momentele scrise în ordinea orelor și fără să se suprapună; altfel scenariul nu se încarcă și mesajul spune de ce. Ajung în `Scenario.moments` (cu `start_t` și `end_t` în secunde simulate) și în `hello.moments`. Un scenariu fără ele are o listă goală. „Seara agentului” are șase.
- Un scenariu poate pune marionete pe hartă de la început, cu `[[puppets]]`: `label` (numele din panou), `ticket` (`true` sau `false`, implicit `true`) și `at`, id-ul unei zone (marioneta stă în mijlocul ei) sau un punct `[x, y]` în metri. Marionetele nu iau nimic din generatorul care conduce mulțimea, deci seara celorlalți este aceeași cu sau fără ele. „Seara demo” are două: „Marioneta cu bilet”, în Berărie, și „Marioneta fără bilet”, în Food Corner.
- `data/lineup.toml`: programul de pe Main Stage din ziua 3 a Beach, Please! 2025, ținut în demo în Nibiru Arena. Orele de început și de sfârșit sunt aceleași ca în programul backend-ului (`backend/festflow/seed_data/beach-please-2025.json`), ca seara simulată și cardurile pe artist să folosească aceleași ferestre: se anunță doar începuturile, un concert ține până când începe intervalul următor (un interval fără artist, „Special Performance”, încheie concertul dinainte, deci între unele concerte rămâne un gol), iar ultimul ține până la 06:00, când se închide complexul. Doar popularitatea este presupunere pentru simulare și stă în acest fișier, legată de `artist_id`. `tests/test_lineup.py` compară orele cu fișierul backend-ului și se omite singur când acesta lipsește, de exemplu în imaginea Docker a simulatorului. Dacă se schimbă programul din backend, copiază aici orele noi și regenerează seara de aur.

## Tema paginii

Camera de control folosește tema comună FestFlow, aceeași ca panoul web și aplicația de iPhone (`design/README.md`). În `src/festflow_sim/ui/` nu se scrie nicio culoare: toate vin din variabilele `--ff-*`.

| Ce înseamnă | Culoarea |
| --- | --- |
| „Cu bilet”, elementul ales, acțiunea principală, telefoanele echipei | Roz (`--ff-ticket`, `--ff-brand`) |
| Promenadă | Albastru deschis (`--ff-promenade`) |
| Personal; forma spune rolul: pătrat la poartă, romb la securitate, cruce la medical | Violet (`--ff-staff`) |
| Încărcarea unei zone: sub 80 %, între 80 și 100 %, peste 100 %; tot așa „în regulă”, avertisment și greșit | Verde, auriu, roșu (`--ff-load-low`, `--ff-load-high`, `--ff-load-full`) |
| Punctele de interes | Gri neutru; pictograma spune felul locului |

Pe hartă, conturul unei zone spune accesul (linie plină unde se cere bilet, întreruptă pe promenadă), iar umplerea spune încărcarea. Pragurile de 80 % și 100 % sunt ale panoului și sunt doar de afișare: nu schimbă nicio cifră.

- **Tokenii.** Simulatorul își servește singur pagina, deci ține o copie a tokenilor în `ui/tokens.css`. Când `design/generated/tokens.css` se schimbă, copia se reface cu comanda de mai jos; `tests/test_theme.py` pică dacă a rămas în urmă.

  ```bash
  cp ../design/generated/tokens.css src/festflow_sim/ui/tokens.css
  ```

- **`style.css`** dă variabilelor lui vechi (`--bg`, `--accent`, `--ok` și celelalte) valorile din tokeni, la început, în `:root`. Transparențele se scriu cu `color-mix(in srgb, var(--…) N%, transparent)`.
- **`theme.js`** citește aceleași variabile o dată, la pornire, pentru tot ce se desenează din JavaScript (harta, graficele, pictogramele). Tot acolo sunt pragurile de încărcare.
- **Literele** sunt cele ale panoului, în `ui/fonts/`, cu licența lor (`OFL.txt`): Plus Jakarta Sans la logo și la cifrele mari, Inter la text, JetBrains Mono la ceas, la viteze și la cifre.
- **Cuvintele** sunt cele din lista `words` din `design/tokens.json`: „Date simulate”, „În incintă”, „Cu bilet”.
- **Lipsește din tokeni** un set de culori pentru cele zece destinații din modul „Destinație”. Până apare, ele sunt culorile temei și amestecuri ale lor, făcute în `map.js`, nu valori scrise local.

## Scorul unei seri, fără camera de control

Ca să se poată spune cinstit dacă cineva care mută personalul ajută, aceeași seară se notează în mai multe moduri: fără dispecer (nimeni nu mută personalul), cu dispecerul automat și, mai târziu, cu comenzile unui agent rejucate. `festflow-sim score` rulează o seară întreagă fără server, cât de repede poate (circa 8–12 secunde pentru „Seară cu provocări”), și scrie scorul ca JSON. Codul este în `src/festflow_sim/score.py`.

```bash
uv run festflow-sim score --scenario seara-provocari --dispatcher on          # JSON pe ieșirea standard
uv run festflow-sim score --scenario seara-provocari --dispatcher off --out off.json
uv run festflow-sim score --scenario seara-provocari --dispatcher on --set queue_demand=1.5 --until 23:00
uv run festflow-sim score --scenario seara-provocari --dispatcher on --write-baseline
uv run festflow-sim score --check-baselines
```

- `--scenario` și `--dispatcher on|off` sunt obligatorii (în afară de `--check-baselines`, care nu se combină cu nicio altă opțiune); `--dispatcher` pune setarea `dispatcher` peste cea din scenariu. `--set cheie=valoare` schimbă alte setări, cu aceleași limite ca în pagină; o cheie necunoscută sau o valoare greșită oprește comanda cu codul 2. `--until HH:MM` oprește rularea la acea oră locală (implicit 06:30, sfârșitul rulării).
- Fără `--out`, pe ieșirea standard apare doar JSON-ul; mersul și durata apar pe ieșirea de erori. Un fișier `--out` care nu se poate crea oprește comanda cu codul 2 înainte de rulare.
- Ceasul merge pe o grilă de 60 de secunde simulate, deci scorul nu depinde de calculator: aceeași seară dă același text, octet cu octet. Citirile făcute pe grilă nu schimbă seara (`tests/test_score.py` compară seara cu și fără ele).
- Din cod, `run_evening(scenariu, setări, until_t=…, script=[(t, comandă), …])` aplică și comenzi la ora lor simulată, în ordinea listei (`t` nu are voie să scadă). O comandă este un dict, ca în `PROTOCOL.md`, sau o funcție care primește motorul la ora `t` și întoarce comanda, o listă de comenzi sau nimic; funcția doar citește motorul, de exemplu ca să aleagă id-ul unui om din personal. O comandă refuzată de motor apare în `refused`, iar rularea continuă; la fel o comandă programată după ora de oprire, care nu se mai aplică.

Ce înseamnă fiecare cifră (timpii sunt în secunde; părțile din întreg au trei zecimale, minutele și secundele una):

| Cheie | Ce este |
| --- | --- |
| `simulated`, `scenario`, `seed`, `dispatcher`, `overrides`, `until_t` | Date simulate; scenariul, sămânța, dacă dispecerul a fost pornit, setările schimbate la rulare, ora la care s-a oprit rularea |
| `people.total`, `entered`, `no_show`, `peak_inside` | Toți oamenii serii, cu valurile din provocări (de aceea 8.100 în „Seară cu provocări”, nu 6.000); intrările în complex, cumulate, pe la porți și apăruți direct; cei care nu au venit; maximul seriei `inside` |
| `staff.total`, `at_end` | Personalul de la începutul rulării și de la sfârșit („personal redus” trimite oameni acasă) |
| `staff.coverage_mean` | Media seriei pe minut `coverage`, de la 18:00 inclusiv până la 06:00 exclusiv (720 de puncte într-o seară întreagă), nu valoarea de la sfârșit; 1,0 înainte de 18:00 |
| `staff.uncovered_staff_minutes`, `moves` | Valorile cumulate ale motorului: minutele în care a lipsit câte un om, câte mutări a hotărât dispecerul |
| `gates.by_gate.<poartă>` | `entered`: trecerile spre interior ale porții; `queue_person_minutes`: suma, pe minutele simulate, a oamenilor de la coadă (seria `queue:<poartă>`), adică oameni × minute de așteptare; `peak_queue`: maximul aceleiași serii. Porțile complexului și poarta Arenei la fel |
| `gates.queue_person_minutes`, `diverted_person_minutes`, `max_wait_s` | Suma pe porți plus minutele pierdute de cei trimiși spre altă intrare de o poartă închisă (pentru vizitator, ocolul este timp pierdut la intrare, ca statul la coadă); acele minute, separat (`gate_diverted_person_minutes` din motor); cea mai lungă așteptare la o poartă, valoarea cumulată a motorului |
| `incidents.resolved`, `failed`, `cleared`, `avg_response_s` | Contoarele motorului; `avg_response_s` este `null` până răspunde cineva la o provocare |
| `incidents.list` | Fiecare provocare, cu starea ei finală, ordonate după `started_t` și `id`. Motorul uită o provocare la zece minute după ce s-a încheiat, deci rularea le citește la fiecare minut. Una închisă de mână apare ca `cleared`. Numărul celor din listă pe fiecare stare trebuie să fie egal cu contorul motorului; altfel diferența apare în `consistency.failed`, cu id-ul `incidents` |
| `stands` | Doar standurile la care se servește un rând (băuturi, mâncare, toalete, magazine; nu activările și atracțiile). `served`, `abandoned`, cumulate; `abandoned_share` = renunțați ÷ (serviți + renunțați); `by_kind` pe categorie, cu cea mai lungă așteptare; `by_zone` adună rândurile standurilor după zona lor (`perimetru` pe promenadă) și categorie |
| `zones.over_capacity_minutes`, `peak` | Minutele în care măcar o zonă a avut mai mulți oameni decât capacitatea ei de la sfârșitul rulării; maximul fiecărei zone |
| `consistency` | Fiecare verificare de tip `error` picată la o citire din 30 în 30 de minute simulate sau la sfârșit, `{"t", "id", "detail"}`. Orice intrare face comanda să iasă cu codul 1, după ce a scris scorul |
| `refused` | Comenzile din `script` care nu s-au aplicat: `{"t", "command", "message"}` |
| `timeline` | Scorul cumulat în timpul serii, ca un reper să poată fi pus lângă o rulare la aceeași oră simulată (mai jos) |

Nu există o cifră unică, combinată: orice pondere ar fi arbitrară. Comparația este tabelul.

**Linia de timp.** `timeline` are un punct la fiecare 600 de secunde simulate, de la t = 600 până la ultimul multiplu de 600 de dinaintea lui `until_t`, plus un punct la `until_t` când acesta nu este multiplu; `last_t` este ora ultimului punct. Cheile: `uncovered_staff_minutes`, `max_gate_wait_s`, `moves`, `gate_queue_person_minutes` (cu minutele ocolului incluse), `gate_diverted_person_minutes`, `incidents_resolved`, `incidents_failed`, `avg_response_s`, `stand_served`, `stand_abandoned`, `entered`, `coverage_mean`. Fiecare se calculează exact ca cifra de la sfârșit cu același nume, dar până în acel moment, deci ultimul punct este chiar scorul final. Toate sunt cumulate de la începutul rulării, în afară de `coverage_mean` (media de la 18:00 până atunci, cel mult până la închidere; 1,0 înainte de 18:00) și `avg_response_s` (media motorului în acel moment). Un punct depinde doar de seara de până la el: o rulare cu `--until` are aceleași puncte ca seara întreagă. `score_at(scor, t)` întoarce punctul de la `t` sau de dinainte, cu ora lui în `t`, ori `None` înainte de primul punct.

**Repere.** Un reper este scorul unui scenariu așa cum e scris, toată seara, păstrat în `baselines/<scenariu>.<on|off>.json`: `--write-baseline` îl scrie (nu se combină cu `--set` și nici cu `--until`; o rulare cu o verificare picată sau cu o comandă refuzată nu devine reper: nu se scrie nimic, iar comanda iese cu codul 1), iar `--check-baselines` rejoacă fiecare fișier din `baselines/` și iese cu codul 1, numind fișierele și cheile care diferă. Un director `baselines/` gol sau lipsă dă tot codul 1: nimic de verificat nu înseamnă „în regulă”. `tests/test_score.py` face același lucru pentru orice fișier din director, deci un reper nou este acoperit fără alt test. Directorul se găsește ca `scenarios/`, după `FESTFLOW_SIM_DIR`; imaginea Docker îl copiază odată cu restul simulatorului.

Acum sunt păstrate „Seară cu provocări” cu dispecerul pornit și oprit:

| Cifra | Oprit | Pornit |
| --- | ---: | ---: |
| Acoperirea medie a nevoilor de personal | 0,532 | 0,979 |
| Minute în care a lipsit câte un om | 2.411,5 | 126,0 |
| Mutări ale dispecerului | 0 | 92 |
| Oameni × minute la cozile porților | 2.764 | 1.468 |
| Cea mai lungă așteptare la o poartă | 285 s | 115 s |
| Provocări rezolvate / pierdute | 2 / 5 | 7 / 0 |
| Timpul mediu de răspuns | — | 145 s |
| Renunțați la standuri | 13.105 (27,0 %) | 12.656 (26,4 %) |

La fel este păstrată „Seara agentului” (`seara-agent`), pornit și oprit; cifrele ei sunt în [Seara agentului](#seara-agentului). În reperele ei, `staff.total` spune 16, deși lucrează 18: cei doi medici adăugați la 17:00 cu `staff add` din scenariu vin după ce scorul a numărat personalul de la pornire. Se repară odată cu scorul, într-un task ulterior.

> **De știut:** când comportamentul motorului se schimbă cu intenție, reperele nu mai corespund și testele pică. Atunci se regenerează cu `--write-baseline` (câte o dată pentru `on` și `off`), iar diferența cifrelor se explică în PR. Un reper nu se regenerează ca să treacă un test fără să știi de ce s-a schimbat.

## Tabloul operațional

Agentul de operațiuni din backend are nevoie de ce ar ști un centru de operațiuni real: câți angajați sunt pe fiecare post și pe ce rol, porțile, incidentele, standurile, setările dispecerului. Cu `--publish --operations`, simulatorul îl trimite întreg, la `PUT /v1/simulation/operations` (`OperationsUpdate` din `contracts/openapi.yaml`). Codul este în `src/festflow_sim/operations.py` (ce conține) și în `server.py` și `publisher.py` (când pleacă).

**Ce conține.**

| Câmp | De unde vine |
| --- | --- |
| `run_id` | Numele rulării: `uuid4`, altul la fiecare rulare nouă, inclusiv după repornirea procesului. Apare și în `hello`, ca `run_uid` |
| `dispatcher` | Setările `dispatcher`, `disp_gate_wait_s`, `gate_rate`, `disp_gate_min` și maximul dispecerului pe o poartă (12) |
| `gates` | Cele trei porți rulate, în ordinea id-ului: deschisă, culoare, culoare de bază, personal care ține culoare, coadă, așteptare, intrări în ultimele 5 minute (ca rândurile `status.gates`) |
| `posts` | Un rând pe loc cu nume (poartă, zonă, alee, incident) care are o nevoie sau are personal ajuns ori pe drum. `present` și `en_route` numără pe cei care acoperă nevoia locului, ca motorul; `staff` îi arată pe toți cei de acolo, pe roluri, deci și medicii care stau de gardă la o scenă. Cine răspunde la un incident stă pe rândul incidentului, nu pe al porții de lângă el (regula 7 a dispecerului), așa că rândul unei porți are exact personalul ei. Ordinea: gravitatea, apoi felul și id-ul locului |
| `incidents` | Provocările deschise și cele încheiate în ultimele 10 minute simulate, cu locul lor (poarta, zona sau aleea pe care stau), termenul (în afară de poarta blocată, unde nu e un termen de sosire), progresul cât se lucrează și textul de stare |
| `staff_pool` | Câte un rând pe rol: toți cei din tură, cei fixați de mână și cei liberi. Liberi sunt cei nefixați care nu răspund la un incident și patrulează sau stau la un post peste ce cere nevoia lui (la post se numără întâi cei fixați, apoi rolurile pe care nevoia le preferă; surplusul sunt ceilalți). Cine e încă pe drum nu e liber |
| `stands` | Fiecare senzor de coadă: id-ul punctului de interes, deschis, câți servește deodată |
| `closed_zone_ids`, `closed_path_ids` | Zonele și aleile închise acum |
| `score` | Scorul simulatorului, singurul bloc calculat din adevărul simulării. `now`: acoperirea nevoilor (a motorului), locurile cu `shortfall` peste zero și suma lor (după contract, cu tot cu cei aflați pe drum), incidentele deschise. `live`: cifrele liniei de timp a scorului (`score.totals_now`) de la începutul rulării până acum. `baselines`: aceleași cifre ale reperelor păstrate (`baselines/<scenariu>.off.json` și `.on.json`), tăiate la ora motorului, doar când rularea este scenariul așa cum e scris (aceleași setări care se aplică doar la repornire: populație, sămânță, ponderi, personal). Linia de timp are un punct la 10 minute; între două puncte, cifrele care cresc continuu (`coverage_mean`, `uncovered_staff_minutes`, `gate_queue_person_minutes`, `stand_served`, `stand_abandoned`, `entered`, `moves`) se interpolează liniar (numerele întregi rotunjite la cel mai apropiat), iar cele care se schimbă la un eveniment (incidentele rezolvate și ratate, așteptarea maximă, timpul mediu de răspuns) sunt ale ultimului punct de la acea oră sau de dinainte. Înainte de primul punct (17:10), interpolarea pornește de la zero, cu acoperirea 1; după ultimul, rămâne ultimul punct; într-un punct, este exact punctul (`operations.cut_baseline`). Așa, `live` nu se compară cu un reper vechi de până la 10 minute |

**Ce lipsește intenționat.** Nimic din adevărul simulării despre vizitatori, în afară de `score`:

- Rândurile zonelor și ale aleilor nu au `detail`: textul motorului spune câți oameni sunt în zonă, respectiv densitatea de pe alee. Doar porțile îl au, construit de simulator din rândul porții: „coadă N, așteptare N min, intrări N în 5 min”, numărători într-un punct, ca la un senzor.
- La un val la o poartă și la o mulțime spre o zonă, textul motorului spune câți dintre ei au ajuns, iar progresul este partea lor. În tablou, textul spune coada și așteptarea porții, respectiv câți oameni de securitate sunt în zonă din câți trebuie, iar progresul lipsește. „După N min au intrat doar K” devine „după N min nu intraseră toți”.
- Prognoza dispecerului pentru o poartă („așteptate N/min” în textul motorului) lipsește: motorul o calculează știind fiecare grup aflat pe drum, adică vizitatori care încă nu au ajuns. Agentul ia sosirile așteptate de la backend, din zonele de apropiere, care sunt produsul. De aceea textul porții nu se taie din al motorului, ci se construiește din rândul porții, ca o formulare nouă a motorului să nu aducă prognoza înapoi.
- Etichetele valurilor și ale mulțimilor nu au mărimea lor („Val la Acces rapid Vest”, nu „…: 900 oameni”; „Mulțime spre Scena centrală”): numărul este câți vizitatori trimite scenariul, pe care nu îl știe niciun centru de operațiuni. „Personal redus: pleacă N oameni” rămâne, pentru că este despre personal.
- Personalul apare doar ca numere pe loc și pe rol. Cine patrulează sau stă într-un punct fără nume (trimis de mână pe o alee liniștită, de exemplu) apare doar în `staff_pool`. Niciun rând nu poartă coordonate.
- `stand_served`, `stand_abandoned` și `entered` lipsesc din `live` și din fiecare reper cât au o valoare între 1 și 9 (0 și 10 sau mai mult pleacă): proiectul nu lasă să iasă din pagina simulatorului nicio cifră despre mai puțin de 10 vizitatori, iar contractul le face pe toate trei opționale. La începutul serii, `entered` lipsește până intră al zecelea vizitator.
- `label` are cel mult 120 de caractere, `detail` și `text` cel mult 200, numele cel mult 80; un text tăiat se termină cu „…”.

**Când pleacă.**

- La fiecare 30 de secunde de pe ceasul simulat: când motorul trece de un multiplu de 30, un singur tablou, la ora motorului, chiar dacă un pas a trecut peste mai mulți multipli (la viteze mari pleacă mai puține tablouri decât puncte din grilă). Camera de control îl construiește după un pas al motorului, ca pe celelalte cozi, niciodată în bucla de evenimente.
- Imediat după o rulare nouă și după orice comandă din camera de control care schimbă motorul (în afară de marionete, care nu apar în tablou), ca backend-ul să vadă o schimbare făcută de mână.
- Cel puțin o dată la 20 de secunde reale, și cât ceasul stă.
- Publicatorul păstrează doar cel mai nou tablou netrimis și trimite cel mult două pe secundă reală. Fiecare tablou este întreg, deci unul mai vechi aruncat nu pierde nimic.
- O cădere de rețea simulată nu oprește tabloul, ca la senzori: ea ține doar evenimentele telefoanelor.

**Răspunsurile API-ului.** 204 înseamnă primit (`publisher.sent_operations` crește). Un API mai vechi, fără adresă (404), este spus o singură dată în `last_error`; restul publicării merge mai departe, iar adresa se reîncearcă la 30 de secunde reale, cu cel mai nou tablou. 422 înseamnă un tablou greșit: apare în jurnal ca `error` (`kind: "operations"`), cu mesajul serverului, crește `publisher.rejected` și nu se mai retrimite. 401 și 403 se tratează ca la celelalte cereri. La orice altă eroare, sau fără răspuns, rămâne cel mai nou tablou și se reîncearcă.

**Nu schimbă seara.** Tabloul doar citește motorul: nu mută pe nimeni, nu trage din generatoarele lui și nu scrie în jurnal. `tests/test_operations.py` rulează „Seară cu provocări” cu un tablou la fiecare 30 de secunde și o compară, la 23:00, cu o rulare fără tablouri (aceeași amprentă, aceeași stare a generatoarelor, același scor), iar cifrele `live` sunt chiar cele ale reperului `on` la fiecare punct al liniei de timp. Fără `--operations`, nu se construiește niciun tablou.

## Coada de comenzi

Agentul de operațiuni din backend și omul care îl supraveghează schimbă lumea simulată prin comenzi puse într-o coadă (interfața „C1”, `contracts/openapi.yaml`: `listSimulationCommands`, `reportCommandResult`, `SimulationCommand`, `CommandResult`). Simulatorul nu primește conexiuni: cu `--publish --operations` (sau `FESTFLOW_OPERATIONS=1`), cel care trimite tabloul operațional citește și coada. Fără opțiune nu pleacă nicio cerere spre coadă și simulatorul se poartă exact ca înainte. Codul este în `src/festflow_sim/inbox.py` (ce înseamnă o comandă pentru motor), `publisher.py` (citirea și răspunsurile) și `server.py` (aplicarea).

**Ce se citește.** `GET /v1/simulation/commands?after=<cursor>`, o dată pe secundă reală și imediat după ce un rezultat a fost primit, ca o rafală să treacă repede; și cât ceasul stă, și în timpul unei căderi de rețea simulate (ea ține doar evenimentele telefoanelor). Comenzile ajung în camera de control în ordinea `sequence`. Camera de control le aplică la fiecare tură a buclei ei, pe firul care ține motorul, deci niciodată în mijlocul unui pas, și trimite rezultatul la `POST /v1/simulation/commands/{id}/result`. Ținta: răspuns în cel mult două secunde reale de la apariția comenzii în coadă (în proba cu backend-ul, între 0,06 și 1,05 secunde). După o comandă aplicată pleacă imediat un tablou operațional nou, în limita celor două pe secundă reală.

**O singură dată.** Camera de control ține, pentru rularea curentă, rezultatul fiecărei comenzi, după `id`. O comandă citită din nou (rezultatul ei nu a ajuns încă sau nu a fost primit) nu se mai aplică: pleacă același rezultat. Cursorul trece de o comandă abia după un răspuns definitiv la rezultatul ei, așa că un rezultat nu se pierde cât trăiește procesul:

| Răspuns la rezultat | Ce face simulatorul |
| --- | --- |
| 200 | Gata; coada se citește din nou imediat |
| 404 | Backend-ul nu mai are comanda (seara lui a fost golită): rezultatul se aruncă, iar jurnalul o spune o singură dată, `warn`, `kind: "publisher"` |
| 409 | Backend-ul are deja alt rezultat pentru comandă, deci ceva e greșit undeva: `error` în jurnal, rezultatul se aruncă |
| 422 | Rezultatul nu va fi primit niciodată: `error` în jurnal, cu mesajul serverului, crește `publisher.rejected`, rezultatul se aruncă |
| altceva sau niciun răspuns | Rezultatul așteaptă și se trimite din nou la următoarea citire |

Un `after` pe care backend-ul nu îl recunoaște (404 sau 422) face ca citirea să o ia de la 0. Un backend fără coadă (404 la `after=0`) este spus o singură dată în `last_error`, restul publicării merge mai departe și coada se încearcă din nou la 30 de secunde reale.

**Cele zece feluri.** O comandă cere starea deja în vigoare: este `applied`, cu `previous_*` egal cu valoarea cerută. Valoarea `previous_*` se citește din motor chiar înainte de aplicare, în același apel. Comanda motorului poartă cine a cerut-o (`issuer`, `decision_id`) de îndată ce motorul are jurnalul de comenzi.

| `kind` | Comanda motorului | `effect` | Refuzuri proprii |
| --- | --- | --- | --- |
| `move_staff` | `staff_send` (rolul tradus: `gate` → `poarta`, `security` → `securitate`), `order` = id-ul comenzii | `staff_moved` | codul motorului; `count` în afara 1–20: `out_of_range` |
| `release_staff` | `staff_free` cu `order` = `command_id` | `staff_moved` (câți au fost eliberați) | `nothing_to_release` (de la motor) |
| `set_gate_lanes` | `gate` cu `lanes` | `previous_lanes` (culoarele de bază) | poartă necunoscută: `unknown_place`; în afara 1–40: `out_of_range` |
| `set_gate_open` | `gate` cu `open` | `previous_open` | `unknown_place`; o poartă blocată de o defecțiune (`gate_failure` activă) cerută deschisă: `conflict` |
| `set_stand_servers` | `stand` pe `senzor-<poi_id>` | `previous_servers` | nu e un stand cu coadă: `unknown_place`; în afara 1–40: `out_of_range` |
| `set_stand_open` | `stand` cu `open` | `previous_open` | `unknown_place` |
| `set_zone_closed` | `zone` cu `closed` | `previous_closed` | zonă necunoscută: `unknown_place`; perimetrul, pe care backend-ul îl știe, dar motorul nu îl poate închide: `unsupported_place` |
| `set_path_closed` | `path` cu `closed` | `previous_closed` | `unknown_place` |
| `notify_visitors` | `notify`: ținta devine `audience` (zonă, poartă de intrare, stand prin senzorul lui; perimetrul înseamnă toată incinta), alternativa devine `suggest`, textul se taie la 180 de caractere | `notified`: `{hidden: false, value: n}` pentru 0 și de la 10 în sus, `{hidden: true}` între 1 și 9 | alee sau incident: `unsupported_place`; poartă propusă altora decât celor de la o poartă, sau invers: `unsupported_place`; zonă sau poartă propusă închisă: `conflict`; restul, codul motorului |
| `set_dispatcher` | `set` `dispatcher` | `previous_enabled` | — |

Înaintea oricărei acțiuni: o comandă cu `run_id` al altei rulări este refuzată cu `stale_run` (fără `run_id` se aplică); după sfârșitul serii, `finished`; un `kind` necunoscut, `unsupported_action`. Orice alt refuz al motorului este `invalid_command`, cu mesajul lui. Un refuz nu schimbă nimic. Mesajele au cel mult 300 de caractere și nu numesc niciun angajat: un mesaj al motorului care ar numi unul este înlocuit cu un text neutru. O eroare a motorului care nu este un refuz se scrie în jurnal ca `error` și primește `invalid_command`, cu un mesaj neutru; camera de control merge mai departe.

**Ce lipsește încă din motor.** Ordinele pentru personal (`staff_send`, `staff_free`) și notificările (`notify`) sunt în motor, deci `move_staff`, `release_staff` și `notify_visitors` se aplică. O notificare poate propune o zonă sau un stand dintr-o zonă; propunerea unei alte intrări este refuzată cu `unsupported_place`, fiindcă motorul nu mută încă oamenii între intrări. Jurnalul cu `issuer` este construit în alt task: `inbox.engine_supports(engine)` îl caută în motor și este singurul loc care întreabă; până ajunge, motorul primește comanda fără cine a cerut-o.

**În pauză și după o repornire.** Cât ceasul stă, comenzile se aplică la ora simulată de atunci (`applied_at`), iar efectul se vede când ceasul pornește; tabloul nou pleacă imediat. „Repornește” (o rulare nouă, alt `run_id`) golește comenzile citite, rezultatele netrimise și rezultatele ținute minte; comenzile rulării vechi care mai apar în coadă sunt refuzate cu `stale_run`. În practică backend-ul le expiră deja când primește tabloul rulării noi, înainte ca simulatorul să le citească.

**În camera de control.** Fiecare comandă aplicată sau refuzată este o intrare în jurnal, `info` sau `warn`, cu `kind: "agent"` sau `kind: "human"`, de exemplu „Agentul: Acces rapid Est: 4 culoare de bază (aplicată)”. `status.publisher.commands_applied` și `commands_refused` le numără. O comandă care schimbă dispecerul trimite paginii și mesajul `settings`, ca un `set` din pagină. Fila „Agent” le arată pe toate la un loc (mai jos).

## Fila Agent

În demo, camera de control de pe laptopul prezentatorului arată dintr-o privire, fără panoul backend-ului: dacă agentul este conectat, ce a ordonat el sau omul, dacă lumea a primit ordinul și dacă seara merge mai bine decât doar cu dispecerul automat sau fără nimeni. Fila doar arată: nu are niciun buton și nu trimite nicio comandă, deci o conexiune doar vizualizare o vede la fel. Datele vin din `status.agent` (`PROTOCOL.md`, „Agentul de operațiuni”), o dată pe secundă reală; codul paginii este `src/festflow_sim/ui/agent.js`.

Fără `--publish --operations` fila are o singură propoziție: „Fluxul operațional este oprit. Pornește simulatorul cu --publish --operations.”

1. **Antetul.** Modul și starea agentului de pe backend (`GET /v1/events/{event_id}/agent/mode`, întrebat la 3 secunde reale, pe un fir propriu): „autonom”, „supervizat”, „oprit” și „rulează”, „în pauză” (cu motivul), „oprit”; o valoare necunoscută apare așa cum vine. Un backend fără agent (404) apare ca „fără agent pe server”, fără nicio eroare, și este întrebat din nou la 30 de secunde. În dreapta, legătura: „conectat”, „fără răspuns de N s” (niciun tablou primit de API în ultimele 30 de secunde reale) sau ultima problemă care ține: un tablou refuzat, coada de comenzi care nu răspunde, livrarea căzută, un alt răspuns decât 200 sau 404 despre modul agentului.
2. **Scorul, pe trei coloane:** „Fără dispecer” și „Doar dispecer” sunt reperele aceleiași seri (`baselines/`, „Scorul unei seri, fără camera de control”), tăiate la ora de acum; „Acum” este `live` din cel mai nou tablou operațional, nu un calcul nou. Rândurile: acoperirea medie, minutele-om neacoperite, cea mai lungă așteptare la porți, minutele-om pierdute la intrări, incidentele rezolvate și cele pierdute, timpul mediu de răspuns, serviții și cei care au renunțat la standuri, mutările de personal. Lângă fiecare cifră din „Acum” stă ▲ (mai bine), ▼ (mai rău) sau = față de „Doar dispecer”, comparate așa cum sunt afișate. Mai bine înseamnă mai mult la acoperire, incidente rezolvate și serviți, mai puțin la rest; mutările nu se marchează. O rulare care nu este scenariul așa cum este scris (altă sămânță, altă populație…) are doar coloana „Acum” și o propoziție care spune de ce. Dedesubt, valorile clipei (`now`): acoperirea, posturile descoperite, oamenii lipsă și incidentele deschise. Un număr de vizitatori între 1 și 9 (serviți, cei care au renunțat), fie `null`, fie lăsat afară din tablou, se scrie „sub 10” și nu se marchează. Unitatea apare o singură dată: în celule („92,5 %”, „70 s”), iar la așteptarea la porți, ale cărei celule nu au unitate, în etichetă („min:s”). În plăcuțele clipei, acoperirea este în procente întregi.
3. **Decizii aplicate lumii.** Comenzile din coada backend-ului aplicate sau refuzate în rularea de acum, cea mai nouă sus, cel mult 30: ora simulată, cine a emis-o („agent” sau „om”, fiecare în culoarea lui), ce cere, cu numele locurilor, și, la una refuzată, codul refuzului în roșu. Un „Repornește” golește lista.
4. **Momente.** Momentele scenariului (`hello.moments`), când scenariul le are: cel în desfășurare este evidențiat, cele trecute sunt estompate.

Cele două culori ale celor care emit comenzi sunt două nume noi în `style.css` (`--issuer-agent`, `--issuer-human`) pentru culori pe care tema le are deja (`--ff-position`, `--ff-brand`); `tokens.css` rămâne copia temei comune. Logica filei se verifică fără browser cu `node tools/agent_tab_check.mjs`.

## Comenzi de dezvoltare

```bash
uv run pytest                           # testele, inclusiv seara de aur
uv run pytest -n 0                      # aceleași teste, pe rând, într-un singur proces
uv run ruff check . && uv run ruff format --check .
node tools/ui_smoke.mjs                 # verifică protocolul pe un server pornit
node tools/ui_smoke.mjs ws://127.0.0.1:8765/ws --agent=full   # cere fila Agent completă (machetă: tools/mock_server.py)
node tools/unit_scene_check.mjs         # verifică ce vede unitatea de la un stand; nu cere server
node tools/agent_tab_check.mjs          # verifică logica filei Agent; nu cere server
uv run festflow-sim map build           # regenerează GeoJSON-ul, desenul și listele de puncte de interes
uv run festflow-sim map check
uv run festflow-sim score --check-baselines   # rejoacă serile de reper din baselines/
```

**Testele de determinism** (`tests/test_determinism.py`) dovedesc promisiunea motorului: aceeași sămânță și aceleași comenzi la aceleași ore simulate dau aceeași seară. Se sprijină pe două amprente din `engine/digest.py`:

- `state_digest`: tot ce hotărăște cum continuă seara (oamenii, grupurile, porțile, zonele, personalul și dispecerul, provocările, standurile, telefoanele, evenimentele programate, generatoarele, setările);
- `StreamDigest`: tot ce pleacă din motor (evenimentele telefoanelor, citirile senzorilor, dispozitivele noi).

Ce rămâne pe dinafară este scris în `EXCLUDED`, cu motivul.

Testele rulează pe „Seară cu provocări”, cu dispecerul pornit și cu lista de comenzi din `tests/data/determinism-script.json`, în care apar fiecare comandă, fiecare acțiune, fiecare fel de incident și de provocare. Seara trebuie să iasă aceeași în toate aceste cazuri:

- rulată de două ori;
- tăiată în mii de bucăți;
- citită ca de server (`hello`, `status`, cadrul, verificările, personalul, provocările, seriile, `inspect`) la fiecare minut simulat și la pași care cad între ciclurile de 30 s ale dispecerului (47,3 s și 13,7 s), cu starea comparată la fiecare jumătate de oră; separat, pe 600 de oameni cu cinci provocări deschise, fiecare citire în parte nu are voie să schimbe amprenta, iar o seară citită la fiecare 0,773 s este aceeași cu una necitită;
- cu sau fără evenimente trimise, golite la orice ritm;
- la orice fereastră a senzorilor;
- în alt proces, cu alt `PYTHONHASHSEED`, până la 23:30.

O comandă refuzată nu trebuie să lase nicio urmă: nici în stare, nici în generatoarele de id-uri, nici în ce urmează să plece. Comenzile pe care doar un scenariu le poate da (`kind = "command"`) au testul lor.

**Ce au găsit testele în motor** (ambele reparate în PR-ul #297, `simulator/score-integrity`):

- `challenges_status()` aducea la zi munca făcută la o provocare (`_ch_sync`), iar `status()` îl apela. O citire între două cicluri ale dispecerului schimba deci starea, iar rotunjirile o puteau duce la altă seară. O prind `test_reading_between_dispatcher_cycles_is_free` și cazul 3.
- `staff remove` cu același id de două ori se aplica pe jumătate și apoi se oprea cu o eroare; `dispatch` și `release` cu id-uri repetate erau primite. O prinde `test_refused_commands_change_nothing`.

Cu reparația intrată, toate testele trec: citirile nu mai scriu nimic, iar un id repetat este refuzat înainte să se schimbe ceva.

O comandă nouă (`_cmd_*`), o acțiune, un incident sau o provocare nouă trebuie adăugate în listă sau într-o excepție cu motivul ei, altfel un test pică. Ce rămâne pe dinafară din stare este fixat în test (`test_what_is_left_out_is_pinned`), iar `test_every_field_moves_the_digest` schimbă pe rând fiecare atribut și fiecare câmp al obiectelor motorului și cere ca amprenta să se miște.

Amprenta citește tablourile fiecărui om doar până la ultimul id dat. Asta e corect doar cât timp, după acel id, fiecare rând păstrează valoarea de umplere, pentru că următorul om creat ia rândul așa cum este. Testele verifică această regulă pe tot parcursul serilor întregi (`beyond_live`).

**O limită știută:** în timpul unei căderi de rețea, evenimentele reținute în coada offline sunt ieșire, nu stare. Două rulări pot avea aceeași amprentă a stării și a fluxului în mijlocul căderii, chiar dacă evenimentele pe care le țin diferă. Diferența apare în flux imediat ce rețeaua revine.

Aceeași amprentă se poate cere din linia de comandă:

```bash
uv run python -m festflow_sim.engine.digest --scenario seara-provocari \
  --script tests/data/determinism-script.json --until 23:30
```

`run_script` nu aplică niciodată o comandă la altă oră decât a ei. Se oprește cu o eroare (`ScriptError`) dacă o comandă are ora înaintea motorului, dacă una cade după `--until` sau dacă un pas al ceasului nu ajunge exact la ora cerută. Lista dată trebuie deci să se oprească la `--until`.

În listă, o comandă cu `"as": "nume"` își păstrează rezultatul, iar `"$nume.cheie"` dintr-o comandă de mai târziu este înlocuit cu el (`"$nume.cheie.0"`: primul element), ca să poată fi atinși oamenii, marionetele sau provocările create înainte. Orice alt text care începe cu `$`, un nume pe care nicio comandă de mai devreme nu l-a dat cu `"as"` sau o cheie care lipsește din rezultat oprește lista cu o eroare. Cu `--incidents <fișier JSON>`, la scenariu se adaugă rânduri de scenariu (`[{"t": secunde, "kind": "command", "cmd": "zone", …}]`), fără un fișier de scenariu nou.

Seara de aur (`tests/golden/seara-mica.json`) ține cifrele scenariului „Seară mică”. Dacă schimbi cu intenție comportamentul motorului sau orele din `data/lineup.toml`, regenerează-le cu `FESTFLOW_UPDATE_GOLDEN=1 uv run pytest tests/test_server.py` și verifică diferența înainte de commit.

### Seara de aur ca flux, cu cifrele așteptate

Ca seara să poată fi rejucată pe backend și verificată, „Seară mică” se exportă în două fișiere, în `tests/golden/`:

| Fișier | Ce ține |
| --- | --- |
| `seara-mica-stream.jsonl.xz` | Tot ce trimite seara la API, un obiect JSON pe linie, în ordinea trimiterii: `{"device": …}` pentru `POST /v1/simulation/devices` (telefonul, biletul, favoriții), `{"reading": …}` pentru `POST /v1/sensor-readings` și evenimentele de locație, neîmpachetate, pentru `POST /v1/location-events`. Este formatul lui `--events-out`, cu o livrare la 30 de secunde simulate. Comprimat cu xz (circa 1,8 MB în loc de 15 MB): se citește cu `xz -dc` sau cu `lzma` din Python. |
| `seara-mica-expected.json` | Cifrele calculate doar din acest flux, după regulile din contract: telefoanele pe zonă și în perimetru la 19:00, 21:00, 23:00, 00:30, 02:00, 04:00 și 06:30 (`phones`), timpul mediu și median pe zonă (`dwell`), sosirile pe 15 minute (`arrivals`), bilet sau promenadă la sfârșitul fiecărui interval (`visitor_split`) și totalurile senzorilor (`sensors`), fiecare pe `ticket` și `promenade`. |

Aceeași sămânță dă același flux, octet cu octet. Regenerarea, după orice schimbare intenționată a motorului, a programului sau a hărții:

```bash
uv run festflow-sim golden              # rescrie ambele fișiere; verifică diferența înainte de commit
uv run festflow-sim golden --check      # doar verifică dacă sunt la zi
```

`tests/test_golden_export.py` pică dacă fișierele nu mai corespund motorului.

Calculul stă în `src/festflow_sim/expected.py` și folosește doar biblioteca standard: nu importă nimic din motor și nimic din `backend/`, ca să poată fi reperul amândurora. Regulile sunt la începutul fișierului. Pe scurt:

- Cifrele sunt în telefoane, fără factor de scalare și fără ascunderea grupurilor de 1–9; acestea se aplică peste ele, acolo unde se afișează.
- O vizită este intervalul `[zone_enter, zone_exit)`, cu evenimentele luate după `occurred_at`. Unde contractul lasă loc de alegere, se aplică regulile documentate de backend: o a doua intrare continuă vizita, intrarea într-o zonă o închide pe cea deschisă în alta și deschide perimetrul, ieșirea din perimetru închide zona.
- Seara ține de la 18:00 la 06:00, ora locală. Timpul petrecut se taie la seară; sosirile sunt intrările în perimetru, fiecare intrare numărată (cele de dinainte de 18:00 sunt în `outside_evening`).
- Cifrele pe moment sunt cele de după toată seara. O vizită se datează la primul punct din zonă, dar pleacă abia după 2 minute de confirmare, iar ieșirea se datează la primul punct din afară și pleacă la al doilea. De aceea ele diferă puțin de `phone_devices` din `seara-mica.json`, care numără vizitele confirmate până în acel moment. Testul verifică și că, din evenimentele trimise până la fiecare moment, calculul dă exact `phone_devices`.

## Harta demo

Harta comună stă în [`map/`](../map/README.md), la rădăcina repo-ului, ca toate componentele să o poată citi: fișierul de folosit este `map/demo-map.geojson`, iar formatul, zonele și regulile sunt descrise în `map/README.md`. Aici, în `simulator/`, stau doar unealta care o generează (`src/festflow_sim/demo_map/`) și testele ei.

Simulatorul caută harta în `map/` sau, dacă este setată, la calea din variabila `FESTFLOW_MAP_DIR` (de exemplu în Docker).
