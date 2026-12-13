# Progres: simulator

Jurnalul de lucru al domeniului `simulator/`. Cele mai noi intrări sunt sus.

## 13 decembrie 2026: zonele de apropiere, pe hartă și în motor (#102, #105)

**Stare:** gata, cu teste. Harta are patru zone de apropiere, iar telefoanele virtuale le numesc pe drum.

- **Harta:** un fel nou de element, `approach_zone` (`id`, `name`, `gate_id`), câte două zone pe fiecare intrare publică, late de cel puțin 100 m, în afara perimetrului și în ultimul inel. Regulile sunt în `festflow-sim map check`; descrierea, în `map/README.md`.
- **Motorul:** cu setarea `approach_zones`, telefoanele cu bilet trimit un `approach` cu `approach_zone_id` când intră într-o zonă, o singură dată pe zonă. 80% dintre grupuri vin pe un drum cu zone (presupunere). Generator separat (`approach_rng`): seara rămâne aceeași om cu om.
- **Scenarii:** pornită în `seara-agent`, `seara-grea`, `seara-demo`, `seara-plina`, `seara-provocari`; oprită în seara de aur, al cărei flux nu s-a schimbat. Reperele de scor nu s-au schimbat.
- **Măsurat** pe `seara-provocari` până la 21:00: 3.937 de evenimente `approach` în loc de 2.820; restul cifrelor sunt identice.
- **Ce lipsește:** grupul trimis la altă poartă după ce a numit o zonă nu își corectează zona; adevărul „câți vin spre fiecare poartă” nu este încă în `status`.
## 13 decembrie 2026: `seara-grea`, seara cu cele mai multe peripeții

**Stare:** gata, cu teste și repere de scor.

- **Scenariul:** `scenarios/seara-grea.toml`, șapte acte și șaisprezece necazuri, câte două-trei deodată, între 18:10 și 00:20; 9 minute și 47 de secunde reale. Fiecare dintre cele zece acțiuni ale agentului este răspunsul bun undeva.
- **Necazuri noi față de `seara-agent`:** două valuri anunțate la porți diferite, o poartă, un bar, o zonă și o alee uitate închise (fără incident pe ele), o mulțime spre Scena Centrală, tură redusă la securitate și dispecerul automat care se oprește la 23:30.
- **Măsurat** (sămânța 12; fără dispecer / dispecerul singur / răspunsul scris de mână): provocări rezolvate 0 / 4 / 8 din 9; minute în care a lipsit câte un om 5.469 / 1.701 / 939; oameni × minute la intrări 44.811 / 38.070 / 7.709. La fel pe semințele 5 și 31.
- **Teste:** `tests/test_seara_grea.py` (11 teste): fiecare act se vede cu dispecerul singur și este rezolvat de răspunsul scris de mână, care folosește toate cele zece feluri de acțiune și dă înapoi tot ce a luat.
- **Repere:** `baselines/seara-grea.on.json` și `.off.json`.
- **Ce lipsește:** scorul nu pedepsește separat o acțiune greșită; tura redusă de la 22:50 nu poate fi câștigată de nimeni.

## 13 decembrie 2026: vizitatorii reacționează la o notificare (`notify`, prima parte din #240)

**Stare:** gata pentru zone, cu teste. `notify_visitors` din coada de comenzi se aplică acum în motor.

- **Comanda:** `notify` cu `audience` (zonă, stand, intrare, regiune sau toată incinta), opțional `suggest` (o zonă sau un stand dintr-o zonă), `share`, `text`. Este în `engine/notify.py` (`NotifyMixin`).
- **Cine este atins:** doar vizitatorii cu aplicația din locul ales. Fără propunere este doar o informare: nu se trage niciun număr și nu se mișcă nimeni.
- **Cine reacționează:** o tragere pe grup atins, din `notify_rng` (generator separat); sub 35% implicit, grupul merge în zona propusă dacă poate. Nu pleacă cei dirijați de mână, cei care pleacă acasă, cei pe care zona nu îi primește și fanii cu concertul în curs sau în următoarele 30 de minute. Cei care merg rămân oameni liberi.
- **Măsurat** pe `seara-provocari` la 20:30, notificare către toată incinta cu Muzeul Planetelor propus: 1.038 de telefoane atinse, 159 de grupuri (454 de oameni) pleacă; în muzeu sunt 306 oameni înainte și în jur de 790 după 8 minute.
- **Refuzuri cu cod:** `unknown_place`, `unsupported_place`, `conflict`, `out_of_range`, `finished`, altfel `invalid_command`; un refuz nu schimbă nimic și nu trage niciun număr.
- **Amprenta:** `notify_rng`, `notifications` și `_notify_seq` au secțiunea lor în `engine/digest.py`; scriptul de determinism are două notificări.
- **Cititorul de comenzi:** limita textului este 180, ca în contract.
- **Teste:** `tests/test_notify.py` (37): cine este atins pentru fiecare fel de audiență, doar aplicația (seara fără telefoane este aceeași cu și fără notificare), partea 0, 1 și cea implicită, o tragere pe grup atins, cei dirijați și cei care pleacă, fanii, zona fără bilet, fiecare refuz cu starea neschimbată, aceeași notificare de două ori dă aceeași seară.
- **Ce lipsește din #240:** propunerea unei alte intrări (mutarea grupurilor între porți), scurtarea pe loc a cozilor de la standuri (`redirected`), setările pentru partea care reacționează și `status.notifications`. Momentul `zona` din `seara-agent` are acum răspuns: răspunsul scris de mână trimite la 22:11 o notificare către toată incinta cu Muzeul Planetelor propus (1.838 de telefoane, 217 grupuri, 654 de oameni pe sămânța 12); la 22:25 în muzeu sunt 747 de oameni față de 99 cu dispecerul singur, iar panoul nu îl mai listează din 22:18. Cifrele răspunsului scris de mână din `README.md` sunt remăsurate.

## 13 decembrie 2026: ordine pentru personal în motor (`staff_send`, `staff_free`)

**Stare:** gata, cu teste. `move_staff` și `release_staff` din coada de comenzi se aplică acum în motor; înainte erau refuzate cu `unsupported_action`.

- **Comenzile:** `staff_send` (rol, număr 1–20, destinație, opțional plecare, id-ul ordinului) alege oamenii, îi fixează și îi trimite; `staff_free` îi eliberează pe cei pe care ordinul îi mai ține. Sunt în `engine/orders.py` (`OrdersMixin`). Totul sau nimic: un ordin refuzat lasă amprenta stării neschimbată.
- **Cine e liber:** o singură regulă în motor (`free_staff`), aceeași cu a tabloului operațional; `tests/test_orders.py` le compară pe toată `seara-provocari`, cu dispecerul pornit și oprit.
- **Locuri:** poartă, zonă, alee, provocare cu oameni (`incident-<id>`). Un medic poate aștepta într-o zonă. Abatere de la planul inițial: tabelul rolurilor pe fel de loc este scris în `orders.py`, iar un test îl ține egal cu rolurile pe care le trimite dispecerul, plus medicul în zonă.
- **Refuzuri:** `CommandError` are acum `code` (implicit `invalid_command`); codurile ordinelor sunt `out_of_range`, `unknown_place`, `unsupported_place`, `no_staff_available`, `unreachable`, `post_locked`, `conflict`, `nothing_to_release`, `finished`. Mesajele spun locul, rolul și numerele, niciodată un om.
- **Fixarea se termină singură:** la sfârșitul provocării la care a trimis ordinul, la ieșirea din tură, la o mutare sau eliberare de mână, la sfârșitul serii.
- **Citiri noi:** `staffing.free`, `staffing.orders`, `staff[].order` (`PROTOCOL.md`). Verificarea `staffing` numără și oamenii ținuți de ordine.
- **Ce nu s-a schimbat:** o seară fără ordine. Seara de aur și reperele trec neatinse.
- **Teste:** `tests/test_orders.py` (46): regula celor liberi, alegerea după drum, fiecare cod de refuz cu starea neschimbată, plecarea dintr-un post, provocarea rezolvată de oamenii trimiși prin ordin cu dispecerul oprit, medicul care așteaptă în zonă și răspunde în 0 s, eliberarea cu dispecerul pornit și oprit, o seară întreagă cu 30 de ordine, repetată cu aceeași amprentă.
- **Testele rulează în paralel:** `pytest-xdist`, un proces pe nucleu și un fișier de teste pe proces (`addopts` din `pyproject.toml`). Suita ajunsese la 18–19 minute în CI, la limita de 20 a jobului, iar prima rulare a acestui PR a fost oprită la limită. Pe laptop: 649 s pe rând, 357 s pe două procese, 222 s pe toate nucleele, cu aceleași rezultate.
- **Ce lipsește:** pagina nu arată încă ordinele; jurnalul cu cine a dat comanda și notificările către vizitatori sunt taskuri separate.

## 13 decembrie 2026: seara agentului, scenariul `seara-agent` (parte din #134)

**Stare:** gata, cu teste. Motorul, scorul, celelalte scenarii, seara de aur și reperele existente sunt neatinse. `seara-demo` a rămas cum era; momentul cerut de #134 stă acum în `seara-agent`, seara pe care rulează demo-ul.

- **Seara:** 6.000 de oameni din program, dispecerul pornit și șase momente, cu orele în `[[moments]]` și în descriere: `tren` 18:40–19:25, `poarta` 19:45–20:20, `baruri` 20:40–21:15, `zona` 21:35–22:25, `medical` 22:45–23:20, `intarziere` 23:40–00:30. Tabelul, viteza și comparația sunt în `README.md`, „Seara agentului”.
- **Momentele în date:** `Scenario.moments` (`id`, `title`, `text`, `start_t`, `end_t`), verificate la încărcare cu mesaje în română (chei necunoscute, id-uri repetate, ore în afara serii, sfârșit înainte de început, ordine, suprapuneri), și `hello.moments` (`PROTOCOL.md`). Pagina nu s-a schimbat.
- **Ceasul:** 10 minute și 49 de secunde reale pentru toată seara (649 s); la momentele 1, 2, 3 și 5 agentul are 80, 67,5, 50 și 75 de secunde reale la 24× de la primul semn, apoi ceasul trece la 72×. Momentul 4 merge la 24× doar între 21:55 și 22:20, momentul 6 tot la 72×.
- **Cifrele, fără dispecer / dispecerul singur / răspunsul scris de mână** (sămânța 12): Acces rapid Est la tren 1.098 / 177 / 22 s cea mai lungă așteptare și 11.653 / 2.278 / 261 de oameni × minute; la poarta blocată 1.150 / 500 / 27 s și 15.446 / 4.112 / 240; la barurile 10 și 12 din Arena, 362 / 389 / 11 renunțați între 20:40 și 21:15, iar în restul serii niciun bar din Arena nu trece de 62 s; Berăria sub un minut; Muzeul Planetelor „de promovat” de la 22:11 / 22:10 / 22:09; urgența medicală pierdută / primul medic după 155 s / 0 s. Toată seara: 4.174,5 / 367,5 / 289,0 minute în care a lipsit câte un om, 2 / 0 / 0 provocări pierdute, 45.377,6 / 21.390,1 / 14.687,0 oameni × minute la intrări, din care 29.405 / 7.860 / 1.851 la cozi și restul pe ocolul de la poarta blocată. Cifrele sunt remăsurate după regulile porții închise din #297; răspunsul scris de mână urmărește barurile până la 20:45, fiindcă pe sămânța 5 al doilea bar trece de 10 minute abia la 20:44. Pe semințele 5 și 31 diferențele rămân de același ordin; pragurile testelor vin din cea mai slabă dintre cele trei.
- **Ce diferă de punctul de plecare al tichetului:**
  - Culoarele trec 12 oameni pe minut, nu 25. La 25 pe minut, o poartă cu 4 culoare ține 100 de oameni pe minut, iar un tren de 900 de oameni în 7 minute nu face coadă; ar fi trebuit valuri de 2.000–2.500 de oameni, care umpleau Berăria.
  - Trenul are 1.200 de oameni (nu 900); la 1.000 de oameni, așteptarea cu dispecerul era la limita țintei de 120 s.
  - Momentul 2 are nevoie de oameni care sosesc: sosirile obișnuite la Vest sunt 10–15 pe minut. Scenariul adaugă un val de 1.500 de oameni pentru Oscar, la Vest, între 19:40 și 19:50 (o comandă `wave` programată, anunțată la 19:25).
  - Barurile: o cauză scrisă în scenariu, nu aglomerația. Cu cele 3 puncte de servire implicite, barurile din Arena trec de 10 minute la fiecare concert mare, deci momentul nu s-ar fi deosebit de restul serii. Acum au 20, 8 și 20 de puncte de servire de la 17:00 (comenzi `stand`), iar în restul serii nu trec de un minut și jumătate. La 20:40, la schimbul de tură, barurile 10 și 12 rămân cu câte un barman, iar la 21:15 vine tura următoare. Barurile din Berărie au 5 puncte de servire, nu 3, ca să rămână libere și cu valurile. Motorul nu trimite pe nimeni la barul vecin (cine găsește coadă prea lungă renunță), deci singurul răspuns este la barul însuși.
  - Muzeul Planetelor pierde atracția între 21:35 și 22:25, nu 21:30–22:30, ca între momente să rămână 20 de minute.
  - Medicii: `staff_medical = 0` și doi medici adăugați la 17:00 la Food Corner și la Scena Centrală. Cu `staff_medical`, primul medic stă mereu în Arena și răspunde în 0 s, deci momentul 5 nu ar avea ce arăta.
  - Fără „personal redus” la 22:45: măsurat cu dispecerul pe semințele 12, 5 și 31, plecarea nu schimbă în același sens răspunsul la urgență (primul medic după 162 / 256 / 213 s cu ea, 189 / 151 / 210 s fără ea, măsurat înainte de #297), deci era doar decor. Momentul 5 arată acum o Arena plină fără medic.
  - Sămânța este cea implicită (12).
- **Răspunsul scris de mână** (`tests/test_seara_agent.py`): la 18:41 și la 19:46, cei 8 oameni de poartă sau de securitate cei mai apropiați de Est, fără să lase o poartă deschisă sub minim, plus 4 culoare la Est; eliberați și culoarele înapoi la 2 la 19:25 și 20:20. La 20:41–20:45, 4 barmani la fiecare bar din Arena cu cel puțin 10 minute de așteptare și mai puțin de 4 barmani, retrași la 21:15 dacă tura următoare nu i-a înlocuit deja. La 22:46, medicul cel mai apropiat de Arena, trimis acolo și eliberat la 22:55, ca dispecerul să-l poată trimite; se mută doar medici. Nu este agentul, ci reperul a ce poate face o comandă la timp.
- **Teste:** `tests/test_seara_agent.py` (structura, ceasul, încărcarea momentelor, fiecare moment în cele trei moduri, aceleași verificări pe sămânța 31, ordinea modurilor, consistența, eliberarea personalului, aceeași seară de două ori). La momentul 3: în afara lui niciun bar din Arena nu trece de 5 minute, primul semn vine după 20:40 și cât ceasul e lent, câștigul răspunsului bun se numără doar în moment, iar la 15 minute după 21:15 toate trei modurile sunt sub 5 minute. La momentul 5: citit chiar înainte și chiar după fiecare comandă, se mută doar medici și nicio poartă nu pierde pe nimeni. Fără cauza scrisă testul momentului 3 pică, la fel și fără răspunsul la baruri. Reperele `baselines/seara-agent.on.json` și `.off.json`.
- **De știut:** culoarele deschise cu `gate lanes` nu cer personal în motor, deci la porți o parte din câștig vine din culoare. Doar culoarele, fără oameni, aproape nu schimbă nimic la tren (172 s în loc de 177 s), fiindcă dispecerul trimite atunci mai puțin personal; la poarta blocată duc Est de la 316 s la 120 s. Doar oamenii, fără culoare: 63 s la tren, 57 s la poarta blocată. În repere, `staff.total` spune 16, deși lucrează 18: medicii adăugați la 17:00 vin după ce scorul a numărat personalul; se repară odată cu scorul. Momentul 4 nu are încă un răspuns: trebuie comanda de notificare.

## 13 decembrie 2026: fila „Agent” în camera de control (pasul S10)

**Stare:** gata, cu teste. Doar de citit: nicio comandă nouă, nimic din motor atins; seara de aur și reperele sunt neatinse. Stă peste coada de comenzi (#329), care stă peste tabloul operațional (#305).

- **Ce arată:** legătura cu backend-ul („conectat”, „fără răspuns de N s” sau problema care ține), modul și starea agentului de pe backend, scorul pe trei coloane („Fără dispecer”, „Doar dispecer”, „Acum”, cu ▲ ▼ = față de „Doar dispecer”), valorile clipei, comenzile din coadă aplicate sau refuzate în rulare (cine, ce, la ce oră, codul refuzului) și momentele scenariului, când există. Fără `--publish --operations`, o singură propoziție. Detaliile: `README.md`, „Fila Agent”.
- **Protocol:** `status.agent`, mereu prezent (`{"enabled": false}` fără flux). Scorul este blocul celui mai nou tablou, nu un calcul nou; `stand_served`, `stand_abandoned` și `entered` între 1 și 9 devin `null` („sub 10”).
- **Cod:** `server.py` (`agent_status`, lista comenzilor ținută lângă `pull_commands`), `publisher.py` (firul `agent-mode` pentru `GET /v1/events/{event_id}/agent/mode` la 3 secunde, 404 fără eroare și reîntrebat la 30 de secunde; `link()`), `ui/agent.js` (funcții pure, testate din Node).
- **Teste:** `tests/test_agent_status.py` (fiecare stare a blocului, numărătorile legăturii, lista de 30 golită la repornire, scorul egal cu al tabloului, fără repere la o rulare necomparabilă, backend-ul cu agent, fără agent și căzut, un apel de mod care atârnă 6 secunde nu întârzie nici tabloul, nici rezultatul unei comenzi, nicio etichetă de angajat și niciun număr mic de vizitatori într-o seară cu 40 de comenzi), `tools/agent_tab_check.mjs` (comparațiile, formatele, momentul curent, tăierea la 30, ce se desenează în fiecare stare), `tools/ui_smoke.mjs` (fila, pe machetă cu `--agent=full` și `--agent=off`, și pe serverul adevărat).
- **Față de backend-ul de probă** (local, pe 8030, „Seară cu provocări” la 72×, cam 30 de secunde reale): trei comenzi puse în coadă au apărut în filă, două aplicate (una de la agent, una de la om) și una refuzată cu `unknown_place`; legătura „conectat”; backend-ul nu are încă agentul (404), deci antetul spune „fără agent pe server”, fără nicio eroare. `ui_smoke` a trecut pe același server.
- **Unde se abate de la planul taskului:** cele două culori noi stau în `style.css` ca nume pentru culori existente ale temei, nu în `tokens.css`, care trebuie să rămână copia exactă a `design/generated/tokens.css` (`tests/test_theme.py`); rândul „incidente rezolvate / pierdute” este împărțit în două rânduri, ca fiecare să aibă semnul lui.

## 13 decembrie 2026: simulatorul citește coada de comenzi și răspunde la fiecare (pasul S2, jumătatea cozii)

**Stare:** gata, cu teste, în spatele aceleiași opțiuni ca tabloul operațional (`--operations` sau `FESTFLOW_OPERATIONS=1`). Motorul, scenariile, seara de aur și reperele sunt neatinse; fără opțiune nu pleacă nicio cerere spre coadă. Stă peste tabloul operațional (#305).

- **Ce face:** citește `GET /v1/simulation/commands` o dată pe secundă reală (și imediat după un rezultat primit), aplică fiecare comandă o singură dată, pe firul camerei de control, și trimite `applied` cu `previous_*` sau `refused` cu un cod stabil din contract la `POST /v1/simulation/commands/{id}/result`. Și în pauză, la ora simulată de atunci. Detaliile, tabelul felurilor și al refuzurilor: `README.md`, „Coada de comenzi”.
- **Cod:** `src/festflow_sim/inbox.py` (singurul loc care știe ambele vocabulare), `publisher.py` (firul `commands`, cursorul, rezultatele care așteaptă), `server.py` (`pull_commands`).
- **Ce lipsește din motor, deocamdată:** ordinele pentru personal, notificările și jurnalul cu `issuer` sunt în alte taskuri. `inbox.engine_supports` le caută; până atunci `move_staff`, `release_staff` și `notify_visitors` sunt refuzate cu `unsupported_action`. Maparea lor este testată acum pe un motor de probă care le are exact cum le descriu taskurile lor; testele pe motorul real sunt scrise și se omit până ajung piesele.
- **Protocol:** `status.publisher.commands_applied`, `commands_refused`; în jurnal, `kind: "agent"` și `kind: "human"`.
- **Teste:** `tests/test_inbox.py`: fiecare fel aplicat, cu rezultat valid după `CommandResult`; fiecare acțiune și inversa ei aduc lumea înapoi; fiecare cod de refuz al simulatorului din contract, fără nicio schimbare în motor; numerele 1–9 ascunse; nicio etichetă de angajat în 60 de comenzi amestecate; o singură aplicare față de un API fals (citiri repetate, POST-uri picate, 404, 409, 422, cursor nevalid); răspuns în două secunde cu ceasul oprit, prin bucla reală; ordinea `sequence`; o rulare nouă; fără opțiune, nicio cerere.
- **Față de backend-ul adevărat** (local, pe 8030): cele șapte feluri care merg azi și inversele lor, toate `applied`, cu rezultatul la 0,55–1,05 secunde de la `created_at` și tabloul cu schimbarea la cel mult 0,49 secunde după; refuzurile `unknown_place`, `unsupported_place` și `unsupported_action` la 0,06–0,57 secunde; o comandă pusă în coadă cu ceasul oprit, aplicată la 14:00:00, ora simulată de atunci. `lanes: 41` nu ajunge în coadă (backend-ul o respinge la validare). O comandă a rulării vechi pusă chiar înainte de „Repornește” a ieșit `expired`: tabloul rulării noi a ajuns înaintea citirii, deci `stale_run` nu s-a putut produce cu backend-ul adevărat (este testat pe API-ul fals).

## 13 decembrie 2026: tabloul operațional pleacă la backend (pasul S1)

**Stare:** gata, cu teste, în spatele opțiunii `--operations` (sau `FESTFLOW_OPERATIONS=1`). Motorul, scenariile, seara de aur și reperele sunt neatinse; fără opțiune, simulatorul se poartă exact ca înainte.

- **Ce pleacă:** `PUT /v1/simulation/operations`, tabloul întreg din contract (interfața „C1”): porțile, personalul pe locuri și pe roluri, incidentele, rezerva pe roluri (`total`, `free`, `pinned`), standurile, zonele și aleile închise, setările dispecerului și scorul simulatorului (`now`, `live`, `baselines`). Detaliile sunt în `README.md`, „Tabloul operațional”.
- **Când:** la fiecare 30 de secunde simulate, după o rulare nouă, după o comandă din camera de control și cel puțin o dată la 20 de secunde reale, și cât ceasul stă. Cel mult două pe secundă reală; dacă așteaptă mai multe, pleacă doar cel mai nou.
- **Răspunsuri:** 404 se spune o dată și se reîncearcă la 30 de secunde reale; 422 intră în jurnal cu mesajul serverului și nu se retrimite; orice altă eroare păstrează cel mai nou tablou.
- **Protocol:** `hello.run_uid` (numele rulării, același cu `run_id` din tablou) și `status.publisher.operations_enabled`, `status.publisher.sent_operations`; în jurnal, `kind: "operations"`.
- **Scor:** `score.totals_now(engine)` dă cifrele unui punct al liniei de timp pentru un motor viu, cu același cod ca linia de timp; un test arată că la fiecare 10 minute ale unei seri întregi sunt egale.
- **Repere tăiate la orice oră:** `operations.cut_baseline` interpolează liniar între două puncte ale liniei de timp cifrele care cresc continuu și ia ultimul punct pentru cele care se schimbă la un eveniment, așa că `baselines` nu mai rămâne cu până la 10 minute în urma lui `live`. Măsurat pe „Seară cu provocări” cu dispecerul pornit, la fiecare 30 de secunde simulate, față de reperul `dispatcher_only` tăiat la aceeași oră, diferența cea mai mare este: acoperirea medie 0,009 (înainte 0,013), minute neacoperite 7,7 (17,5), minute-om la cozile porților 511,6 (1 279,0), serviți la standuri 40 (877), plecați de la standuri 32 (643), intrați 1 147 (1 067), mutări 5 (7). În medie, diferența este cel mult jumătate din cea de înainte (la acoperirea medie, 0,52 din ea). Cele două vârfuri rămase sunt salturi, nu curburi: valul de la poarta Vest (19:30) și mulțimea de la 21:40, ai cărei 1 200 de oameni intră toți deodată pe punctul de la 21:40, așa că linia de la 21:30 o ia înaintea lui `live` pe tot intervalul.
- **Sub 10 vizitatori:** `stand_served`, `stand_abandoned` și `entered` lipsesc din `live` și din repere cât au o valoare între 1 și 9.
- **Unde se abate de la planul taskului:** cine răspunde la un incident de lângă o poartă stă pe rândul incidentului, nu pe al porții, deci rândul porții are exact personalul ei; `score.now.needs_open` și `staff_shortfall` se numără din `shortfall`-ul rândurilor, ca în contract (cu cei aflați pe drum), nu din scorul motorului; la valuri și mulțimi, textul și progresul motorului spun câți dintre oameni au ajuns, deci în tablou sunt înlocuite cu ce măsoară centrul de operațiuni; textul unei porți se construiește din rândul ei, fără prognoza dispecerului („așteptate N/min”), iar etichetele valurilor și ale mulțimilor nu au mărimea lor.
- **Teste:** `tests/test_operations.py` (o seară întreagă „Seară cu provocări” cu un tablou la 30 de secunde: valid după contract, fiecare câmp recalculat din starea motorului la 20 de momente, nimic din adevărul despre vizitatori, locuri cunoscute de backend, aceeași seară ca fără tablouri, reperele tăiate exact în punctele liniei de timp, la mijloc media lor, niciodată în scădere și aproape de `live`, nicio cifră între 1 și 9 vizitatori; trimiterea, pe un API fals) și `tests/test_score.py` (`totals_now`).
- **Față de un backend adevărat** (ramura `backend/ci-proof`, local, pe 8030): o seară întreagă „Seară cu provocări”, 103 tablouri (la 10 minute și la fiecare schimbare a unei provocări), toate primite cu 204, fără niciun 422; `test_a_picture_reaches_a_real_backend` trece; simulatorul pornit cu `--publish --operations` la 720× a trimis 129 de tablouri, iar `GET /v1/events/beach-please-2025/operations` a dat ultimul, cu același `run_id` și `status: ok`. Fără `FESTFLOW_API_URL` și token, testul se omite.

## 13 decembrie 2026: testul de determinism (#238, pasul S0a)

**Stare:** gata. Motorul, scenariile, seara de aur și `PROTOCOL.md` sunt neatinse; s-a adăugat doar un modul care citește motorul.

- **Amprenta stării:** `engine/digest.py`, `state_digest(engine)`: un sha256 a tot ce hotărăște cum continuă seara. Citește `vars(engine)` cu un canonicalizator, deci un câmp nou intră singur; ce rămâne pe dinafară stă în `EXCLUDED`, cu motivul (intrările statice, jurnalul, bufferele de ieșire și generatoarele de id-uri, cache-ul verificărilor). Un tip necunoscut ridică eroare. `state_summary` dă amprenta pe secțiuni (oameni, grupuri, porți, zone, personal, provocări, standuri, telefoane, evenimente programate, generatoare, setări, senzori, mers automat), ca un test să spună unde diferă două seri.
- **Amprenta fluxului:** `StreamDigest`, un sha256 pentru fiecare flux trimis (dispozitive, evenimente, citiri de la porți, citiri de coadă), același la orice ritm de golire.
- **Teste:** `tests/test_determinism.py`, pe „Seară cu provocări”, cu lista de comenzi din `tests/data/determinism-script.json` (fiecare comandă, acțiune, incident și provocare). Seara trebuie să fie aceeași în mai multe cazuri:
  - rulată de două ori și tăiată în mii de bucăți;
  - citită ca de server la fiecare minut și la pași de 47,3 s și 13,7 s, cu starea comparată la fiecare jumătate de oră;
  - cu și fără evenimente, golită la 30 s și la 3.000 s;
  - cu altă fereastră a senzorilor;
  - în alte două procese, cu `PYTHONHASHSEED` diferit, până la 23:30.

  Comenzile refuzate nu trebuie să lase urme, nici în generatoarele de id-uri și nici în ce urmează să plece. Comenzile programate dintr-un scenariu (`kind = "command"`) au testul lor. Serile întregi („Seară cu provocări”, „Seara demo”, „Seară mică”) dau aceeași amprentă de două ori, fără verificări de consistență picate.
- **Câmpurile:** ce rămâne pe dinafară este fixat în test. Pe un motor mic, cu de toate, fiecare atribut și fiecare câmp al obiectelor motorului este schimbat pe rând, iar amprenta trebuie să se miște (`test_every_field_moves_the_digest`).
- **Tablourile fiecărui om** se citesc doar până la ultimul id dat. Regula de care depinde asta (după ultimul id, rândurile păstrează valoarea de umplere) este scrisă în `digest.py` și verificată pe tot parcursul serilor întregi.
- **`run_script`** nu aplică nicio comandă la altă oră decât a ei și nu completează un loc greșit: în aceste cazuri se oprește cu o eroare.
- **Ce s-a găsit în motor:** două defecte, reparate în #297 (`simulator/score-integrity`):
  - O citire schimbă seara: `challenges_status()` scrie munca făcută la o provocare (`_ch_sync`), iar `status()` îl apelează. O citire între ciclurile de 30 s ale dispecerului mută deci starea, iar rotunjirile pot duce la altă seară. O prind `test_reading_between_dispatcher_cycles_is_free` și cazul 3.
  - `staff remove` cu același id de două ori se aplică pe jumătate și se oprește cu `ValueError`; `dispatch` și `release` cu id-uri repetate sunt primite. O prinde `test_refused_commands_change_nothing`.

  Cu #297 intrat, toate testele trec. Tot #297 a reparat și abaterea găsită la prima rundă: după închiderea unei intrări, unele grupuri apăreau de două ori în lista sosirilor așteptate.

## 13 decembrie 2026: scorul și prognoza dispecerului nu mai mint (#258, #260, #262, parte din #268)

**Stare:** gata, cu câte un test de regresie pentru fiecare reparație, picat pe codul de dinainte și trecut după. Seara de aur (`seara-mica`) nu s-a schimbat; nicio tragere nouă din generatoarele comune.

- **Închiderea porților nu mai crește scorul (#258).** O poartă închisă la care stau oameni la coadă intră în scor: așteptarea ei este cât stau deja la poarta închisă plus cât ar dura coada la redeschidere, și apare în `max_gate_wait_s` și în `gates[].wait_s`. Poarta păstrează nevoia pe care ar avea-o dacă s-ar redeschide acum, cel puțin `disp_gate_min` („Poartă închisă cu coadă la …”). Cei trimiși spre altă intrare (de la coada porții care se închide sau ajunși la ea cât e închisă) își adună minutele pierdute pe drum în cheia nouă `gate_diverted_person_minutes`, din `score` și din `series`. „Poartă blocată” se judecă tot după intrările rămase deschise.
- **De ce nevoia porții închise nu este doar minimul.** Cu nevoia de `disp_gate_min`, în scenariul din #258 („Seară plină”, ambele intrări închise 19:00–20:00), închiderea tot ar fi îmbunătățit scorul: acoperirea medie pe oră 0,52 față de 0,43 cu porțile deschise, iar minutele-om lipsă 335 față de 437,5. Cu nevoia pe care ar avea-o poarta la redeschidere, cifrele de la 20:00 sunt:

  | „Seară plină”, 19:00–20:00 | Porți deschise | O intrare închisă | Ambele închise |
  | --- | ---: | ---: | ---: |
  | Acoperire medie în ora închiderii | 0,428 | 0,310 | 0,197 |
  | Minute-om lipsă | 437,5 | 501,0 | 1194,0 |
  | Așteptarea maximă la o poartă (s) | 58 | 400 | 5794 |
  | Minute-om pierdute pe drum spre altă intrare | 0,0 | 14573,6 | 0,0 |

  Cele 5794 s, refăcute de mână: Acces rapid Vest s-a închis la 19:00, coada s-a format 15,5 s mai târziu, la 20:00 avea 1326 de oameni la 3 culoare × 12 oameni pe minut, deci 3584,5 s + 1326 ÷ 36 × 60 s = 5794,5 s.
- **Omul de la poartă redevine culoar (#260)** după un incident la poarta lui de bază, rezolvat, pierdut sau închis de mână. Verificarea `staffing` rămâne verde.
- **Personalul trimis de mână pe o alee aglomerată este steward (#262)** când ajunge, dacă aleea are atunci nevoie de stewarzi: e numărat la `present`, grăbește mersul, iar dispecerul nu mai trimite alții. Cine răspunde la un incident acolo nu este steward.
- **Prognoza sosirilor:** un grup trimis spre altă intrare nu mai apare de două ori în lista celor pe drum (cu „Seară cu provocări” și Acces rapid Vest închisă la 19:31, prognoza pentru Est era cu până la 39 de oameni prea mare), iar grupurile care nu vin (cele care nu mai vin deloc și cele care ar ajunge după închidere) nu mai sunt numărate (#268).
- **Virgulă zecimală** în textele dispecerului: jurnal, `needs[].detail`, `challenges[].text` („așteptare 1,3 min”) (#268).
- **„Seară cu provocări”, scorul la sfârșitul serii**, înainte și după (aceeași seară, aceleași 92 de mutări, aceeași amprentă a serii):

  | Cifră | Dispecer pornit, înainte | după | Dispecer oprit, înainte | după |
  | --- | ---: | ---: | ---: | ---: |
  | Provocări rezolvate / pierdute | 7 / 0 | 7 / 0 | 2 / 5 | 2 / 5 |
  | Timp mediu de răspuns (s) | 145 | 145 | — | — |
  | Așteptarea maximă la o poartă (s) | 115 | 115 | 285 | 285 |
  | Minute-om lipsă | 126,0 | 126,0 | 2411,5 | 2411,5 |
  | Mutări | 92 | 92 | 0 | 0 |
  | Minute-om pierdute pe drum spre altă intrare | — | 54,9 | — | 52,2 |

  Singura cifră nouă vine din „Poartă blocată” de la 00:20: cei care ajung la Acces rapid Est cât e blocată merg spre Vest. Coada de la Est era goală la 00:20, deci nimeni nu a așteptat la poarta închisă, iar provocarea se încheie ca înainte („rezolvată”, la 00:35, cu „așteptarea cea mai lungă: 0,0 min”). Prognoza fără grupurile care nu vin nu a schimbat nicio hotărâre a dispecerului în această seară.
- **Oameni × minute la intrări** (`gates.queue_person_minutes` în `festflow-sim score`, `gate_queue_person_minutes` în linia de timp) cuprind acum și minutele pierdute pe drumul ocolit pe lângă o poartă închisă, adică `gate_diverted_person_minutes` din motor până în acel moment. Pentru vizitator, ocolul este timp pierdut la intrare, ca statul la coadă. Partea aceasta apare și separat, în `gates.diverted_person_minutes` și în cheia nouă din linia de timp `gate_diverted_person_minutes`.
- **Reperele** `baselines/seara-provocari.on.json` și `.off.json` sunt regenerate cu `festflow-sim score --write-baseline`. Seara și hotărârile sunt aceleași; se mișcă doar oamenii × minute la intrări, cu minutele celor care au ocolit Estul blocat la 00:20:

  | Cifră | Pornit, înainte | după | Oprit, înainte | după |
  | --- | ---: | ---: | ---: | ---: |
  | `gates.queue_person_minutes` | 1468,0 | 1522,9 | 2764,0 | 2816,2 |
  | `gates.diverted_person_minutes` (nou) | — | 54,9 | — | 52,2 |
  | `timeline.gate_queue_person_minutes` | | +54,9 din punctul de la 00:30 | | +52,2 din punctul de la 00:30 |
  | `timeline.gate_diverted_person_minutes` (nou) | — | 0 până la 00:20, apoi 54,9 | — | 0 până la 00:20, apoi 52,2 |

  Celelalte cifre nu s-au schimbat: acoperire medie 0,979 / 0,532, minute-om lipsă 126,0 / 2411,5, așteptarea maximă la porți 115 / 285 s, provocări rezolvate 7 / 2 și pierdute 0 / 5, mutări 92 / 0.
- **Teste:** `tests/test_dispatch.py`, secțiunea „score integrity”, plus serile întregi „Seară cu provocări”, „Seara demo” și „Seară plină”, cu dispecerul pornit, cu și fără porți închise de mână, verificate la 30 de minute.
- **După verificare, încă șase reparații:**
  - **Valul la o poartă** nu mai poate fi câștigat închizându-i poarta. Pe terenul gol, un val de 2.500 de oameni la Vest se pierdea după 16 minute; cu poarta Vest închisă după o secundă, se încheia „rezolvată, 0,0 min”. Acum se pierde și cu poarta închisă („așteptarea a ajuns la 12 min”). Cât poarta valului e închisă, se judecă cea mai lungă așteptare la intrări.
  - **Poarta blocată** se judecă după toate celelalte intrări, deschise sau închise de mână. Înainte, închiderea Estului în timpul unei blocări a Vestului dădea „rezolvată, 2,5 min” cu oameni blocați afară; acum provocarea este pierdută.
  - **Stewarzii puși dinainte:** cine stă de mână pe o alee devine steward al ei la primul ciclu după ce aleea se aglomerează. Când aglomerația trece, nu mai este steward, dar rămâne pe loc.
  - **Poarta închisă:** așteptarea și nevoia ei se socotesc cu debitul și culoarele din clipa închiderii. Șase oameni adăugați la o poartă închisă nu-i mai scad așteptarea (înainte 1538 s → 1335 s).
  - **Dispecerul și porțile închise:** nu trimite și nu ține la o poartă închisă mai mult de `disp_gate_min` oameni (câmpul `aim` al nevoii). Scorul păstrează nevoia întreagă.
  - **Teste noi** pentru trei mutații care supraviețuiau: filtrul porților la „Poartă blocată”, legarea ca steward la sosire și sosirile de după închidere în prognoză.
- **Citirile nu mai schimbă seara.** `challenges_status()` (și deci `status()`) aducea la zi munca făcută la provocări în clipa citirii, iar suma împărțită altfel dădea altă seară: două rulări cu 600 de oameni, seed 4242 și cinci provocări, una citită la 0,773 s și una necitită, nu mai ajungeau la aceeași stare la 23:30. Acum citirea arată munca și cei prezenți de acum fără să le scrie. Fiecare citire (`status`, `staffing_status`, `challenges_status`, `queues_status`, `frame`, `series`, `inspect` pe om, angajat, grup, val, poartă, zonă, alee și regiune, `hello`) are un test cu amprenta stării înainte și după; `check_consistency` scrie doar în jurnal și în propria evidență. Seara de aur, reperele și amprentele de la sfârșitul serii pentru „Seară mică”, „Seară cu provocări” și „Seara demo” sunt aceleași.
- **`staff` cu un id repetat** (`dispatch`, `release`, `remove`) este refuzat („id repetat”) și nu schimbă nimic. Înainte, `remove` scotea primul om și se oprea cu eroare internă la al doilea, iar `dispatch` și `release` treceau.
- **Cea mai lungă așteptare poate ieși mai mică cu o poartă închisă:** cu poarta valului închisă, valul ocolește spre Est și sosește mai rar acolo. De aceea `max_gate_wait_s` iese 738 s, față de 953 s fără închidere, iar minutele-om lipsă 162,5 față de 163,0. Costul se vede în oameni × minute la intrări, care includ ocolul: 42.487 față de 20.967.

## 13 decembrie 2026: scorul unei seri, fără camera de control (#239, pasul S5a)

**Stare:** gata, cu teste. Motorul, scenariile, seara de aur și `PROTOCOL.md` sunt neatinse; nicio cifră a serii nu s-a schimbat.

- **Comanda:** `festflow-sim score --scenario … --dispatcher on|off` rulează o seară întreagă fără server și scrie scorul ca JSON (`format: 1`), cu o linie de timp la fiecare 10 minute simulate. Definițiile cifrelor sunt în `README.md`, „Scorul unei seri, fără camera de control”, și la începutul lui `src/festflow_sim/score.py`.
- **Repere:** `baselines/seara-provocari.on.json` și `.off.json`. `--check-baselines` și `tests/test_score.py` le rejoacă; ies identice, octet cu octet.
- **Dispecerul, pe „Seară cu provocări”:** oprit, acoperirea medie este 0,532, lipsesc 2.411,5 minute-om, se pierd 5 din 7 provocări, iar la porți se așteaptă 2.764 de oameni × minute. Pornit: 0,979, 126 de minute-om, 7 din 7 rezolvate, 1.468 de oameni × minute, 92 de mutări.
- **Verificat de mână:** un val de 300 de oameni la o poartă cu un culoar (25 pe minut) stă la coadă 1.654 de oameni × minute, față de triunghiul 300 × 12 min ÷ 2 = 1.800 (−8 %); 600 de oameni pe două culoare: 3.312 față de 3.600 (−8 %). Citirile făcute în timpul serii nu o schimbă: aceeași amprentă cu și fără ele, cu dispecerul pornit și oprit.
- **Pentru pasul următor:** `run_evening(..., script=[(t, comandă)])` primește și funcții care citesc motorul la ora `t` și întorc comenzile, iar `score_at(scor, t)` dă punctul din linia de timp de la acea oră.

## 13 decembrie 2026: artistul întârziat nu mai trece de închidere, valuri anunțate dinainte, comenzi programate (#135)

**Stare:** gata, cu teste. Seara de aur (`seara-mica`) nu s-a schimbat; nicio tragere nouă din generatoarele comune pe drumurile pe care le rulează scenariile de azi.

- **Artistul întârziat (#135):** concertele de după cel întârziat se mută doar cât să nu se suprapună, fără cele 5 minute de pauză adăugate până acum, iar niciunul nu mai trece de 06:00. În „Seara demo”, după cele 15 minute ale lui A$AP Rocky, Lil Baby cântă 01:45–03:00, iar IAN 05:15–06:00 (înainte: 05:40–06:40). O pauză din program înghite întârzierea: Killa Fonic întârziat 30 de minute îl mută pe Oscar doar 5. O întârziere care ar lăsa un concert cu mai puțin de `min(durata lui, 10 min)` este refuzată și nu schimbă nimic.
- **Val anunțat dinainte:** `wave` și provocarea `gate_surge` primesc `lead_s` („Anunțat cu” în formularul provocării, construit din `hello.challenges[].fields`, deci pagina nu s-a schimbat). Oamenii sosesc peste `lead_s`, iar telefoanele celor cu bilet și aplicație trimit `approach` pe același drum ca restul publicului. Provocarea se judecă abia de la prima sosire posibilă, cu termenul mutat la fel. Prognoza dispecerului îl vede, ca până acum, doar în ultimele cinci minute.
- **Comenzi programate:** un scenariu poate rula `gate`, `zone`, `path`, `stand`, `wave`, `staff` și `set` la ore fixe (`kind = "command"`). Ele nu intră în `command_log`, nu rulează în modul manual, iar un `cmd` nepermis oprește încărcarea scenariului.
- **Teste:** `tests/test_engine.py` (programul după întârzieri, valul anunțat, comenzile programate) și `tests/test_dispatch.py` (provocarea anunțată, prognoza, `seara-provocari` până la 21:00 cu aceeași amprentă și aceleași numere de evenimente ca înainte).
- **De știut:** un `set` programat schimbă setarea, dar pagina nu primește mesajul `settings` (îl trimite doar serverul, după un `set` din pagină); valoarea nouă apare la următorul `hello`.

## 12 decembrie 2026: camera de control pe tema comună (#194)

**Stare:** gata. Motorul, scenariul, seara de aur și `PROTOCOL.md` sunt neatinse; nicio cifră nu s-a schimbat.

- **Culorile:** `style.css` este pe variabilele `--ff-*` (corespondența din macheta `design/machete/planse/40-simulator/style-dupa.css`, îmbinată peste fișierul de azi), iar cele aproape 190 de culori din fișierele JavaScript se citesc o dată din aceleași variabile, în `ui/theme.js`. În `ui/` nu mai e scrisă nicio culoare în afara copiei de tokeni; `tests/test_theme.py` verifică asta.
- **Harta:** conturul unei zone spune accesul (plin la „cu bilet”, întrerupt la promenadă), umplerea spune încărcarea, cu pragurile panoului (80 % și 100 %; înainte 50/85 % pe hartă și 70/90 % în tabel). Perimetrul este o linie întreruptă. Personalul are un singur violet, iar forma spune rolul. Punctele de interes sunt gri. Elementul ales și telefoanele echipei sunt în rozul de brand.
- **Tokenii și literele:** `ui/tokens.css` este copia `design/generated/tokens.css`, verificată de un test; `ui/fonts/` ține literele panoului, cu licența OFL.
- **Cuvintele:** „Date simulate” (pastilă cu contur), „În incintă”, „Cu bilet”.
- **Unde se abate de la machetă:** modurile „Stare”, „Destinație” și „Telefon vs realitate” nu apar în machetă; folosesc culorile temei, cu legenda lor. „Destinație” are nevoie de zece culori, pe care tokenii nu le au: sunt culorile temei și amestecuri ale lor. În grafice, sosirile și intrările sunt albe, plecările și ieșirile gri, cozile aurii, iar estimarea violet, ca verdele să rămână doar pentru încărcare. Inelul telefonului real care merge singur este roz, nu verde.
- **Verificat:** `uv run pytest`, `ruff`, `festflow-sim golden --check`, `node tools/ui_smoke.mjs`, `node tools/unit_scene_check.mjs`. În Chrome fără interfață, la 1440×900, pe „Seara demo” la 22:48: fila „Zone”, „Grafice”, „Senzori” cu fereastra cozii, o zonă aleasă, „Personal”, modurile „Stare” și „Destinație”. Fără erori în consolă.
- **Neverificat:** pe un telefon și în panoul web (`/live`, `/simulare`), unde pagina apare încadrată.

## 12 decembrie 2026: ce vede senzorul de la stand

**Stare:** gata în camera de control. Motorul și protocolul nu s-au schimbat: pagina construiește vederea din `status.sensors`.

- **Ce apare:** fereastra cozii are două file, „Coada” și „Ce vede senzorul”. A doua arată radarul unității văzut de sus (evantaiul de ±60° până la 6 m, cel mult trei oameni, cu urma lor), conul laserului cu distanța măsurată și zona numărată, după cardul „De sus” din aplicația senzorului.
- **De unde vin oamenii:** din coada standului. `ui/unitview.js` ține capul cozii (cel mult șase oameni încap în zona numărată), după `BarQueue` din `sensors/simulate.py`. Omul de la tejghea pleacă la `service_s ÷ servers` secunde simulate (sau `service_s ÷ oameni`, când sunt mai puțini oameni decât puncte de servire), ceilalți fac un pas, iar radarul îi pierde pe o parte dintre cei opriți. Un stand închis își pierde coada.
- **Alegerea făcută:** scena stă în pagină, nu în motor. `status` vine o dată pe secundă reală, prea rar pentru o vedere care se mișcă, iar scena nu schimbă nicio cifră a serii. Merge în timp simulat: se oprește cu ceasul și ține ritmul standului la orice viteză. Pornește din id-ul senzorului, deci același stand arată la fel pe orice calculator.
- **Verificare:** `node tools/unit_scene_check.mjs`, 16 verificări, fără server: cel mult trei ținte și doar în evantai, laserul citește omul cel mai apropiat sau nimic, ritmul de servire, coadă goală, stand închis, salt de ceas. În Chrome fără interfață, pe „Seara demo” la 23:00: fila deschisă cu ceasul oprit și la 10×, fără erori în consolă.
- **Neverificat:** pe un telefon și în panoul web (`/live`).

## 12 decembrie 2026: comutatorul „Merge singur” în camera de control (#157)

**Stare:** gata, cu teste de protocol și verificat în pagină pe un simulator local cu un telefon real pus de mână în motor. Nu a fost încercat cu un iPhone adevărat: asta este #158.

- **Protocol** (`PROTOCOL.md`, „Telefonul real care merge singur”): acțiunea `auto` la comanda `puppet`, `inspect.external` și `inspect.autowalk`, bitul 6 din `flags`. Toate câmpurile sunt opționale.
- **Pagină:** comutatorul apare în inspector doar la un telefon real, în locul butonului „Șterge marioneta”. Marcajul are un inel verde care se rotește cât merge singur. Inspectorul arată starea, ținta, până când stă și de ce s-a oprit.
- **Verificat în Chrome fără interfață:** pornit (ținta „Ascultă Oscar în Arena”, „Stă până la 20:42”), apoi tras cu `puppet move`: comutatorul trece pe oprit, cu „tras cu mouse-ul”. Fără erori în consolă.
- **Teste:** trei teste noi în `tests/test_server.py`: comanda și starea din `inspect`, refuzul pentru o marionetă obișnuită, un vizitator și o conexiune doar de vizualizare, setarea schimbată din pagină.

## 12 decembrie 2026: mersul automat ajunge la punte, cu favoriții din API (#155)

**Stare:** gata, cu teste pe API-ul fals. Nu a fost rulat cu puntea și cu un iPhone adevărat: asta este #158. Comutatorul din camera de control vine cu #157.

- **Ținte:** `ControlRoom.push_autowalk` trimite locul fiecărui telefon care merge singur prin `publisher.move_real_phone`, cel mult o dată la 2 secunde reale pe telefon și doar dacă s-a mișcat. În zece minute reale la 72× (o seară întreagă) pleacă 94 de ținte, sub limita de 300.
- **Fără ecou:** ținta proprie citită înapoi din API nu mută marcajul și nu oprește mersul; mecanismul exista deja pentru mutările cu mouse-ul. O mutare din panoul web oprește mersul, iar ținta ei nu se retrimite.
- **Favoriți:** `Publisher` îi citește în firul care citește și marionetele, la apariția telefonului și apoi o dată pe minut real; `ControlRoom.sync_favorites` îi dă motorului. 404 înseamnă niciun favorit; la altă eroare rămâne ce se știa.
- **Viteza:** serverul îi dă motorului viteza de redare la fiecare schimbare, pentru oprirea minimă în timp real.
- **Teste:** 7 teste noi în `tests/test_server.py`, între care cele trei din criteriile de acceptare.

## 12 decembrie 2026: telefonul real merge singur prin festival (#154)

**Stare:** gata în motor, cu teste. Încă nu se vede nicăieri: comutatorul din camera de control vine cu #157, iar drumul spre punte și favoriții din API cu #155.

Marcajul unui iPhone real se mișca doar tras cu mouse-ul, deci recapitularea din aplicație rămânea aproape goală. Acum motorul îl poate trage el, ca pe un vizitator obișnuit. Regulile sunt în `README.md`, „Telefonul real care merge singur”; codul în `engine/autowalk.py`.

- **Cum alege:** folosește codul de decizie al vizitatorilor (`_choose`, `_plan`), pe un grup privat pe care nu îl ține nicio listă și cu un generator propriu, pornit din `device_id`, pus în locul celui al mulțimii doar pe durata apelului.
- **De ce nu schimbă seara:** marcajul rămâne marionetă. Poziția lui pe graful de alei stă într-un obiect separat, deci niciun contor de zonă, de alee, de coadă sau de senzor nu îl vede.
- **Cifre, pe „Seara demo”, cu doi favoriți și mers de la 17:30:** 16 opriri în 6 zone diferite, la Arena pe toată durata ambelor concerte favorite, plecare spre ieșire la 05:57.
- **Alegere:** o oprire ține cel puțin 20 de secunde reale (reglabil), adică 24 de minute simulate la 72×. Dacă până la favorit nu mai încape o oprire întreagă, telefonul se plimbă pe promenadă.
- **Teste:** `tests/test_autowalk.py`, 11 teste, între care cele două din criteriile de acceptare: aceeași seară pentru mulțime cu mersul pornit și oprit; patru zone și prezența la scena favoritului.

## 12 decembrie 2026: cozile pe hartă și fereastra cozii

**Stare:** gata în camera de control. Motorul și protocolul nu s-au schimbat: pagina desenează ce primea deja în `status.sensors`.

- **Pe hartă:** fiecare stand cu oameni la rând are o etichetă cu numărul lor, colorată după așteptare (sub 5 minute, 5–10, peste 10). Cu harta apropiată, coada se vede om cu om sub stand, primii 48; eticheta are mereu numărul întreg. Un grup de standuri arată suma cozilor și culoarea celei mai lungi așteptări. Cu toată harta în ecran apar doar cozile de cel puțin 5 oameni sau cu peste 5 minute de așteptare. Un stand închis are un semn roșu.
- **Fereastra cozii:** un clic pe un stand cu senzor (pe hartă, în lista de puncte sau în fila „Senzori”) deschide deasupra lui o fereastră cu numărul de persoane de la coadă, așteptarea estimată, punctele de servire și coada desenată om cu om, primii 60, fiecare colorat după cât mai are el de așteptat. Tot acolo: serviți, renunțări, oameni în apropiere și butoanele de închidere și de servire. Fereastra urmărește standul când harta se mișcă și se închide cu ×, cu Esc sau când alegi altceva.
- **Reparat pe drum:** un clic pe un rând din fila „Senzori” trecea pe fila „Detalii”, deci caseta standului ales nu se vedea niciodată. Acum fila rămâne deschisă.
- **Verificat:** în Chrome fără interfață, pe „Seara demo” la 22:30 și la 00:30: harta întreagă, harta apropiată, bar, toaletă, activare, stand închis și redeschis, clic din fila „Senzori”, Esc, vederea doar cu harta. Fără erori în consolă.
- **Neverificat:** pe un telefon și în panoul web (`/live`), unde harta simulatorului apare încadrată.

## 12 decembrie 2026: senzori de coadă la fiecare stand

**Stare:** gata în simulator și în camera de control, cu teste. Cifrele nu se trimit la API: contractul nu are o citire de coadă.

Simulatorul avea doar senzorii de la porți (modul „poartă” al unității din `sensors/`). Acum are și modul „coadă la bar”, la fiecare punct de interes unde se stă la rând sau lumea se oprește: 31 de baruri, 53 de standuri de mâncare, 3 grupuri de toalete, 29 de magazine (adăugate pe 12 decembrie, pentru pagina de business), 23 de activări ale partenerilor și 13 atracții, adică 152 de senzori de coadă pe lângă cei 3 de la porți. Regulile sunt în `README.md`, „Senzorii din incintă”, iar mesajele în `PROTOCOL.md`, „Senzorii de coadă”.

- **Ce se vede:** fila „Senzori” din camera de control, cu totalul pe incintă, cifrele pe fiecare fel de stand, lista standurilor după așteptare (la activări, după interesul din ultimele 30 de minute) și intrările și ieșirile de la porți. Comanda `stand` închide un stand sau schimbă câți oameni servește deodată.
- **Alegerea făcută:** cozile sunt un strat peste seară, nu comportament al oamenilor de pe hartă. Varianta în care oamenii merg la stand și stau la rând ar schimba deciziile fiecărui grup, deci seara de aur și toate cifrele comparate cu backend-ul. Stratul are generatorul lui de numere: un test arată că seara este identică, la bit, cu cozi și fără.
- **Cifre, pe „Seara demo” (6.000 de oameni, sămânța scenariului):** cea mai lungă așteptare din seară este de aproape 22 de minute, la un bar din Nibiru Arena, după miezul nopții. În toată seara sunt servite cam 18.000 de băuturi și 3.300 de mese, iar activările strâng cam 2.000 de opriri; la baruri renunță cam 5.100 de oameni, la toalete cam 2.800. Sunt presupuneri de simulare, nu măsurători.
- **Verificare:** `stand_queues` compară, la fiecare stand, cei veniți cu cei serviți, cei care au renunțat și cei de la coadă. `tests/test_queues.py` are 8 teste.

**Ce urmează, în alte domenii:**

1. Contract: o citire de coadă (senzor, moment, oameni la rând, serviți, așteptare estimată), PR separat direct în `main`; este primul pas din issue #29.
2. Simulatorul trimite citirile de coadă la API, pe aceeași cale ca pe cele de la porți; unitatea reală la fel, din modul bar.
3. Backend și panou: coada la fiecare stand și interesul pe activare.

## 12 decembrie 2026: ceasul nu mai așteaptă după coadă; testul pe un API adevărat

**Stare:** reparația ceasului este gata, cu test pe API-ul fals. Testul de integrare există, dar nu a fost rulat pe un backend adevărat la această schimbare: Docker nu rula și nu a fost pornit. Rularea cap-coadă consemnată rămâne cea din PR #57. Această intrare înlocuiește ce scria mai jos, la intrarea despre motor, despre apelurile care lipseau din backend.

### Ceasul pleacă înaintea următorului lot (#89)

Până acum, `Publisher._pass` citea ceasul o singură dată, la începutul trecerii, iar trecerea se încheia doar când toate cozile erau goale în același timp. Motorul adaugă evenimente tot timpul, deci cu un API lent (de exemplu prin tunel) pauza și schimbarea vitezei nu mai plecau, iar ceasul backend-ului mergea mai departe la 72× cât camera de control stătea în pauză.

Acum, un ceas pus cu `set_clock` pleacă înaintea fiecărui lot, oricât de pline ar fi cozile. Ordinea unei rulări noi rămâne aceeași: golire (cu `--reset-api`), ceas, telefoane, apoi citiri și evenimente.

`tests/test_publisher_clock.py` verifică asta cu un API fals care răspunde în 0,3 s la orice apel și cu evenimente oferite continuu, 4.000 pe secundă, de peste două ori mai multe decât poate primi. Pauza și trecerea la 10× ajung la API după 0,25–0,30 s, adică cel mult cât lotul aflat deja pe drum, cu coada încă plină. Pe codul vechi, același test pică: ceasul nu pleacă deloc.

### Apelurile din backend

Citite din `backend/festflow/api/` (`simulation.py`, `ingestion.py`, `aggregates.py`, `live.py`), în codul adus la zi din `main`. Toate cele cinci apeluri pe care le face simulatorul există acum.

| Apel | Ce face | Cine îl folosește din `simulator/` |
| --- | --- | --- |
| `POST /v1/simulation/reset` | Golește seara: evenimente, citiri, ținte de marionete, ceas și telefoane virtuale | Trimiterea la API, doar cu `--reset-api` |
| `PUT /v1/simulation/clock` | Ceasul evenimentului | Trimiterea la API: la pornire, la pauză, la schimbarea vitezei și la 10 s cât seara merge |
| `POST /v1/simulation/devices` | Înregistrează telefoanele virtuale. Un singur favorit necunoscut respinge cu 422 tot lotul | Trimiterea la API |
| `POST /v1/sensor-readings` | Citirile senzorilor | Trimiterea la API |
| `POST /v1/location-events` | Evenimentele telefoanelor | Trimiterea la API |
| `GET /v1/simulation/puppets`, `POST /v1/simulation/puppets/{device_id}/move` | Țintele marionetelor | Nimeni încă; citirea lor se face separat |
| `GET /v1/clock` | Ceasul, așa cum îl vede backend-ul | Testul de integrare |
| `GET /v1/events/{event_id}/occupancy`, `/dwell`, `/visitor-split`, `/sensors` | Cifrele serii | Testul de integrare citește ocuparea |

### Rularea cap-coadă (#88)

- **Nu a fost refăcută aici.** La această schimbare Docker nu rula și nu a fost pornit, deci criteriile 1 și 2 din #88 nu sunt verificate de ea.
- **Consemnată în PR #57** (Compose complet): pe un Mac arm64, sub alt nume de proiect și cu alte porturi, pornire de la zero, 2.114 telefoane și evenimente primite fără refuzuri, iar a doua pornire păstrează datele. Prin Compose, simulatorul pornește cu comanda din `simulator/Dockerfile`: `--publish --reset-api --wait-for-start`, cu scenariul implicit `seara-demo`. PR-ul nu notează viteza și nici `queued` sau `errors`.
- **Comparația din PR #59**, pe seara demo, între cifrele backend-ului și adevărul din simulator: în incintă 2.710 oameni adevărați față de 2.690 estimați la 21:00 și 3.151 față de 3.101 la 23:00; în Arena 1.397 față de 1.231 și 1.154 față de 1.121. Totalurile senzorilor coincid exact cu contoarele porților. Zonele ies puțin sub adevăr pentru că telefoanele confirmă intrarea cu întârziere (vezi „Ce arată simulatorul despre măsurătoare”, mai jos). Comparația este în oameni estimați, nu în telefoane pe zonă față de `status.zones[].phone_devices` la 21:00, 23:00 și 02:00, cum cere #88: aceea nu a fost făcută.
- **Testul de integrare:** `tests/test_api_integration.py`. Rulează doar când `FESTFLOW_API_URL` este setat și doar pe un backend de pe aceeași mașină (`127.0.0.1`, `localhost`, `::1`), pentru că golește seara de pe API. Altfel este sărit, inclusiv pentru adresa publică și pentru `http://api:8000` din containerul simulatorului. Publică `seara-mica` până la 21:00, 23:00 și 02:00, cu ceasul pus în pauză la fiecare oprire, și cere: `rejected == 0`, `errors == 0`, coada goală și tot ce s-a oferit trimis; `GET /v1/clock` arată ultimul ceas (pauză, 72×, 02:00), iar ocuparea are `as_of` pe același ceas. Telefoanele pe zone nu le compară.

  ```
  FESTFLOW_API_URL=http://127.0.0.1:8000 FESTFLOW_API_TOKEN=… uv run pytest tests/test_api_integration.py -v
  ```

### Poarta personalului și senzorul real

- `poarta-personal` („Intrare personal”, în spatele Arenei) are `access: "staff"`, iar senzorul ei, `senzor-poarta-personal`, este singurul real (`virtual: false`). Nicio alee nu duce la ea și simulatorul o ignoră, deci senzorul numără doar oameni adevărați (`map/README.md`).
- Backend-ul (PR #59) o arată în `GET /v1/events/{event_id}/sensors`, cu `access`, dar nu o folosește în niciun reper al factorului de scalare: numără personal, nu vizitatori. Felul porții se ia din hartă, chiar dacă baza de date a rămas în urmă.
- Senzorul real trimite pe ceasul `wall`, iar serverul îi așază citirile pe ceasul evenimentului din ultimul `PUT /v1/simulation/clock` (`contracts/README.md`, „Timp simulat”). De aceea contează reparația de mai sus: cu ceasul backend-ului rămas la 72× cât camera de control e în pauză, trecerile adevărate ar apărea la altă oră a serii.

### Ce rămâne

1. Rularea pe un backend local: testul de integrare și `seara-mica` cu `--publish --reset-api` la 72×, până la `rejected == 0` și `queued == 0` (criteriul 1 din #88).
2. Telefoanele pe zonă din ocupare față de `status.zones[].phone_devices`, la 21:00, 23:00 și 02:00 (criteriul 2 din #88).

## 12 decembrie 2026: dispecerul automat și provocările

**Stare:** gata în motor, cu teste. Pagina care le arată vine separat (ramura de interfață). Cu dispecerul oprit, seara este neschimbată: seara de aur dă aceleași cifre.

Ce face acum simulatorul:

- **Vede unde e nevoie de personal**, la fiecare 30 de secunde simulate: culoare la porți (după coadă și după sosirile așteptate în următoarele cinci minute), securitate în zone după mărimea mulțimii, stewarzi pe aleile blocate, medici sau securitate la incidente. Nevoile și scorul se calculează și cu dispecerul oprit.
- **Mută singur personalul**, când setarea `dispatcher` este pornită. Regulile sunt în `README.md`: rolul potrivit și drumul cel mai scurt, niciun post lăsat sub nevoia lui, timp minim la post, cei trimiși de mână rămân pe loc. Fiecare mutare apare în jurnal cu motivul ei.
- **Primește provocări** din pagină sau din scenariu: urgență medicală, incident de securitate, val la o poartă, mulțime spre o zonă, personal redus, poartă blocată. Fiecare se încheie cu „rezolvată” sau „pierdută”.
- **Scenariul „Seară cu provocări”** (`scenarios/seara-provocari.toml`) pornește dispecerul și îi dă șapte provocări la ore fixe.
- **Harta detaliată ajunge în camera de control:** `hello.map.pois` trimite cele 177 de puncte de interes, iar `hello.map.poi_categories` cele opt categorii cu numărul fiecăreia. Sunt doar pentru afișare; oamenii din simulare nu merg încă la ele. Ramura este adusă la zi cu `main`, deci are și schema hărții și listele de puncte.

### Cât ajută dispecerul

| Situație | Fără dispecer | Cu dispecer |
| --- | --- | --- |
| Val de 1.500 de oameni în 5 minute la Acces rapid Vest, cu un om la poartă și opt în patrulare | Coada dispare după 20 min 30 s; cea mai lungă așteptare 15 min; provocare pierdută | Primii oameni sunt trimiși în aceeași clipă, iar primul ajunge după 2 min; coada dispare după 9 min; cea mai lungă așteptare 5,1 min; provocare rezolvată |
| Urgență medicală de gravitate 2 la Berărie, cu medicii în zonele cu scenă | Pierdută: nimeni nu ajunge în 6 minute | Rezolvată în 11 min 42 s; primul medic ajunge după 3 min 25 s, iar amândoi se întorc apoi la posturile lor |
| „Seară cu provocări”, toată seara | 2 rezolvate, 5 pierdute; 2.352 de minute-om descoperite | 7 rezolvate, 0 pierdute; răspuns mediu 136 s; 104 minute-om descoperite; 89 de mutări |
| „Seara demo”, fără provocări | 1.535 de minute-om descoperite | 40 de minute-om descoperite, cu 34 de mutări în toată seara |
| „Seară plină”, 15.000 de oameni, porți lente | 7.696 de minute-om descoperite; cea mai lungă așteptare 25 min 41 s | 975 de minute-om descoperite; cea mai lungă așteptare 21 min 35 s: personalul nu ajunge pentru porți atât de lente |

Un „minut-om descoperit” este un minut simulat în care a lipsit un om dintr-un loc unde era nevoie de el.

### Alegeri făcute

| Alegere | De ce |
| --- | --- |
| Nevoile se calculează pe o grilă fixă de 30 de secunde simulate | Aceeași seară la orice viteză de redare; verificat în teste și cu timpul tăiat neregulat |
| Dispecerul vede sosirile din următoarele cinci minute | În sistemul real acesta este rolul prognozei din ETA. Aici motorul știe cine este pe drum, deci prognoza lui este perfectă; cea reală nu va fi |
| Un post nu este lăsat sub nevoia lui; doar un incident poate lua un om de la o acoperire clar mai puțin gravă | O urgență medicală sau un conflict nu pot aștepta; restul mutărilor nu trebuie să creeze o gaură ca să astupe alta |
| Timp minim la post (5 minute de la sosire) și un prag mai lejer pentru plecare decât pentru chemare | Fără ele, personalul ar face naveta la fiecare fluctuație. În „Seara demo” un om este mutat cel mult de 6 ori în 13 ore |
| Personalul care răspunde la un incident merge de 1,8 ori mai repede | Altfel medicii nu ar ajunge la timp dintr-un capăt în altul al complexului |
| Un om de securitate la 600 de vizitatori, minimum un om la fiecare poartă deschisă | Presupuneri pentru demo, schimbabile din setările „Dispecer” |
| O provocare închisă de mână apare ca rezolvată, dar nu intră în scor | Scorul judecă doar ce a rezolvat sau a pierdut dispecerul |
| Un steward pe o alee blocată mărește viteza de mers cu un sfert | Efectul trebuie să existe, ca mutarea să conteze, dar să rămână modest |

### Verificarea independentă a dispecerului

O verificare cu context curat a trecut dispecerul prin reproduceri și prin comenzi la întâmplare. Evidențele au rezistat; a găsit însă opt defecte de comportament, toate reparate și acoperite de teste:

| Defect | Reparația |
| --- | --- |
| Un incident părăsit de cel care lucra la el rămânea deschis pentru totdeauna | Starea se recalculează după ce omul chiar a plecat; incidentul primește un termen nou din acea clipă și este pierdut dacă nu vine nimeni |
| La două urgențe deodată, una primea toți medicii și cealaltă niciunul | Fiecare incident primește primul om înainte ca vreunul să îl primească pe al doilea; unul nou, fără nimeni, poate lua un om de la unul cu cel puțin doi |
| Dispecerul lua personal de la o poartă cu coada peste țintă | Culoarele se calculează ca așteptarea celor de la coadă să nu treacă de țintă, iar de la o poartă peste țintă nu pleacă nimeni |
| Un medic era trimis la un incident de pe o alee închisă și se învârtea pe loc | O țintă de pe o alee închisă este de neatins: nu se trimite nimeni, textul provocării o spune, iar cine era pe drum este chemat înapoi |
| Nevoile și scorul din pagină rămâneau în urmă cu până la 30 de secunde | Câți oameni sunt la fiecare nevoie se numără în clipa mesajului |
| „Poartă blocată” accepta Poarta Arenei, dar judeca doar intrările în complex | Se acceptă doar intrările în complex |
| Personalul adăugat de mână putea umple un incident peste cât cerea | Se leagă cel mult câți cere incidentul; ceilalți rămân personal obișnuit |
| Un om de securitate putea fi numărat și ca un culoar al porții, și ca răspuns la un incident | Un om acoperă un singur lucru; verificarea `staffing` o controlează |

Tot atunci: un val așteptat la o poartă cântărește acum cât unul sosit, deci nu mai pierde personalul în fața unei nevoi mai mici; la sfârșitul serii, provocările rămase deschise se încheie ca pierdute; repornirea din pagină cu dispecerul pornit are test.

Rămas cum este, cu bună știință: o acoperire obișnuită (poartă, zonă, alee) nu ia oameni de la altă acoperire obișnuită, oricât de gravă ar fi. Dacă tot personalul este deja la posturi unde e nevoie de el, o coadă nouă la o poartă așteaptă până se eliberează cineva. Doar incidentele pot împrumuta.

### Limite de știut

- Dispecerul mută doar personal. Nu închide porți, nu schimbă capacități și nu redirecționează vizitatori; acestea rămân ale operatorului.
- Nevoia de la Poarta Arenei se bazează doar pe coada văzută, fără prognoză: nu există o evidență a celor care se îndreaptă spre Arena.
- Cu personal prea puțin, nevoile cele mai grave sunt acoperite întâi, iar restul rămân descoperite și se văd în `staffing.needs`.
- La „Personal redus” și „Poartă blocată” nu răspunde nimeni anume, deci `responders` este gol; rezultatul se judecă după nevoile rămase descoperite, respectiv după așteptarea la celelalte porți.
- Cifrele din tabel sunt ale motorului; pagina nouă nu a fost încă rulată pe motorul cu dispecer.

## 12 decembrie 2026: harta detaliată în `main`, cu schemă și liste pentru celelalte echipe

**Stare:** gata, cu teste. Harta cu punctele de interes intră în `main` fără motorul de simulare, iar celelalte echipe primesc tot ce le trebuie ca să o folosească fără să intre în simulator.

- **`map/demo-map.schema.json`:** JSON Schema (draft 2020-12) pentru tot fișierul GeoJSON: fiecare `kind`, proprietățile obligatorii și opționale, `zone_type`, categoriile, forma id-urilor. Este închisă (`additionalProperties: false`), deci o proprietate nouă în hartă cere și o schimbare în schemă. Testele validează exportul cu ea, verifică opt exporturi stricate care trebuie respinse și cer ca listele din schemă să fie cele din `demo_map/model.py`. Dependență nouă doar pentru teste: `jsonschema`.
- **`map/pois.json` și `map/pois.csv`:** punctele de interes ca listă plată (`id`, `name`, `category`, `brand`, `legend`, `legend_section`, `zone_id`, `lat`, `lon`, `x_m`, `y_m`, `footprint_m`), generate de `map build` din aceeași hartă. `map check` pică dacă sunt vechi sau lipsesc. `lat` și `lon` sunt exact coordonatele din GeoJSON.
- **`map/copiaza-in-backend.sh`:** aduce la zi copia din `backend/festflow/seed_data/`; cu `--check` doar verifică.
- **`map/README.md`, „Ghid de integrare”:** câte o rețetă pentru backend, iOS, web, MCP și simulator, cu codul rulat pe fișierele reale, tabelul categoriilor și limita: un stand de 5 m nu poate fi geofence.
- **Teste:** 93 în total, cu 13 mai multe.
- **Alegeri:** coloana `footprint_m` păstrează numele din GeoJSON (cererea spunea `footprint`), iar `legend_section` a intrat în liste, pentru că același semn apare în mai multe secțiuni ale legendei. În CSV, `footprint_m` este scris ca JSON, `[17.0, 30.0]`. Fișierul CSV este UTF-8 fără BOM; Excel pe Windows îl deschide corect doar prin „Import”.

## 12 decembrie 2026: harta detaliată, cu puncte de interes

**Stare:** gata, cu teste. Echipa a cerut pe hartă „toate zonele de activare, toaletele, standul Red Bull și standurile celorlalți comercianți”. Tot ce apare pe harta oficială și lipsea din harta demo a intrat ca puncte de interes: 177.

Ce s-a adăugat:

- **Un fel nou de element.** Un tabel `[[pois]]` în `map/demo-map.toml`, un element `Point` cu `kind: "poi"` în GeoJSON și un marcaj în desen, cu semnul din legenda oficială și cu lista pe secțiunile legendei alături. Proprietăți: `id`, `name`, `category`, `zone_id` (zona care îl conține sau `perimetru`, calculată din poziție) și, opțional, `brand`, `legend`, `legend_section`, `footprint_m`.
- **Opt categorii:** `toilet` 3, `food` 53, `drink` 31, `shop` 29, `activation` 23, `attraction` 13, `service` 20, `medical` 5.
- **Red Bull** este semnul „U” din legenda Parteneri și apare în trei locuri: în grupul de activări de lângă roata panoramică, în grădinile de deasupra Arenei și pe bulevardul de est.
- **Toaletele** sunt trei grupuri: în spatele Berăriei, la capătul de est al bulevardului de nord și în Arena.
- **Standurile comercianților:** cele 48 din Food Corner (53 de puncte, pentru că cinci apar în două locuri), cele 8 cafenele și baruri cu nume (10 puncte), cele 27 de pe Fashion Street și cele 21 de baruri fără nume.
- **Partenerii:** toate cele 22 de litere din legendă, 24 de puncte.
- **Reguli noi în validare:** id unic în toată harta, categorie cunoscută, punctul stă în perimetru și la cel puțin 1 m de marginea oricărei zone, `zone_id` corespunde poziției, două puncte stau la cel puțin 2 m unul de altul, iar toaletele și standurile stau la cel mult 40 m de o alee sau de o zonă.
- **Nimic din ce exista nu s-a schimbat:** cele 9 zone, 3 porți, 3 senzori, perimetrul, cele 32 de noduri, cele 33 de segmente și ancora sunt aceleași. În GeoJSON, rândurile vechi sunt identice; s-au schimbat doar versiunea hărții (2 → 3) și virgula de după ultimul segment.
- **Teste:** 80 în total, cu 25 mai multe: numărul pe categorii, fiecare semn din legendă, Red Bull și toaletele, id-urile, `zone_id` față de geometrie, fiecare regulă nouă, exportul și dus-întorsul prin GeoJSON, desenul și lista din `map/README.md`, care trebuie să corespundă hărții.

### Cum au fost citite și verificate pozițiile

Legenda a fost citită din imaginea oficială (3840 × 2016 px) mărită de două ori; toate intrările ei sunt lizibile. Harta a fost parcursă în zece decupaje mărite, cu o grilă de 100 px, iar porțiunile dese au fost reluate la mărire de 3–6 ori. Fiecare semn a fost trecut din pixeli în metri cu aceeași scară ca zonele, 0,296 m pe pixel. La sfârșit, toate cele 177 de puncte au fost desenate peste imaginea oficială și comparate unul câte unul: fiecare cade pe semnul lui, cu o abatere de 1–2 m. Imaginea și decupajele nu sunt în repo.

### Ce nu s-a putut citi sau plasa

- Două semne roz de lângă Muzeul Planetelor, „I” și „W”, nu au nicio intrare în legenda Parteneri. Nu au fost puse pe hartă.
- „Check-in” este în legendă, dar pictograma lui nu apare nicăieri în complex.
- Pizza Mafia este în legendă și la Food Corner, și la Music Spot, cu același număr 17. Cele două semne „17” de pe hartă sunt trecute ca standuri de mâncare; nu se poate spune care este locul cu muzică.
- Trei puncte mici poartă pictograma „Spital”; au rămas cu numele din legendă, deși sunt probabil puncte de prim ajutor.
- Barul de lângă heliport este în afara perimetrului, iar a doua tiroliană, de la Scena centrală spre Magazin Lidl, nu are semn în legendă.

### Alegeri făcute

| Alegere | De ce |
| --- | --- |
| Puncte, nu zone | Un stand are 3–6 m, iar GPS-ul greșește cu 5–15 m. Un geofence pe un stand ar da cifre inventate |
| Nicio zonă nouă | Grupul de activări de lângă roata panoramică (11 activări, roata și trei standuri) are 73 × 48 m și ar încăpea ca zonă. O zonă nouă cere însă un nod de intrare și o alee, schimbă destinațiile motorului de simulare și ar sta lipită de aleea de vest, la sub 6 m de axul ei. Rămâne de hotărât de echipă |
| Câte un punct pentru fiecare apariție pe hartă | Red Bull și 5 To Go apar de trei ori, cinci standuri de mâncare de două ori. Id-urile sunt numerotate: `partener-red-bull`, `-2`, `-3` |
| Un grup de automate lipite este un singur punct | Cele patru automate de top-up de la intrarea de vest și cele patru de lângă toaleta de nord |
| `brand` doar la parteneri și la locurile „by” un partener | La standurile comercianților, numele este chiar comerciantul |
| „La îndemână” înseamnă cel mult 40 m de o alee sau de o zonă, doar pentru toalete și standuri | Toaleta de vest este la 56 m de cea mai apropiată alee din graf, dar la 16 m de Berărie; Magazin Lidl este la 66 m de o alee și la 30 m de Scena centrală. Al doilea punct al sistemului de garanție este la 54 m de orice; serviciile nu intră sub regulă |
| Numele sponsorilor apar acum pe hartă | Intrarea despre harta refăcută spunea „fără sponsori”. Cererea echipei îi aduce ca puncte de interes; numele zonelor au rămas cele oficiale, fără sponsori |
| Versiunea hărții a trecut de la 2 la 3 | Conținutul s-a schimbat, chiar dacă doar prin adăugare |

### De făcut de către celelalte echipe

- **Contracte** (PR separat, direct în `main`). Azi `GET /v1/events/{event_id}/zones` întoarce doar `perimeter` și `zone`, iar `ZoneFeature.geometry` este un poligon. Este nevoie de:
  1. un endpoint nou, `GET /v1/events/{event_id}/pois` (`getPois`), cu filtre opționale `category` și `zone_id`. Nu se extinde `/zones`: clienții generați îl decodează ca poligoane;
  2. schemele `PoiCollection`, `PoiFeature`, `PointGeometry` și `PoiProperties`. Obligatorii: `kind` (doar `poi`), `id` (`Slug`), `name`, `category`, `zone_id` (`Slug`, id-ul unui element din `/zones`). Opționale: `brand`, `legend`, `legend_section` (text) și `footprint_m` (două numere pozitive);
  3. tipul `PoiCategory`, listă închisă: `toilet`, `food`, `drink`, `shop`, `activation`, `attraction`, `service`, `medical`;
  4. în `contracts/README.md`, secțiunea „Zone”: punctele de interes nu sunt zone, nu apar ca `zone_id` în `zone_enter` sau `zone_exit` și au id unic în toată harta. Schema evenimentelor de locație nu se schimbă;
  5. opțional, o unealtă MCP care caută puncte după nume, marcă, categorie sau zonă, în `contracts/mcp/tools.src.yaml`;
  6. dacă echipa vrea cifre pentru parteneri, un agregat nou de trafic în apropiere pe grupuri de puncte, cu raza de cel puțin 25 m. Nu „vizite la stand”.
- **Backend:** încarcă elementele `poi` din `map/demo-map.geojson` odată cu zonele și le servește. Cifrele unei zone se leagă de punctele din ea prin `zone_id`. Copia hărții din `backend/festflow/seed_data/` a fost adusă la zi în același PR, pentru că `tests/test_content.py` cere să fie identică cu originalul; încărcarea de azi ia din ea doar perimetrul și zonele, deci nu se schimbă nimic în API.
- **Aplicația iOS:** un strat de puncte pe ecranul cu harta, cu pictograma după `category`. Fără geofence-uri și fără evenimente pentru puncte.
- **Panoul web:** un strat de puncte, cu filtru pe categorie și pe marcă.
- **Simulatorul:** telefoanele virtuale merg spre zone, iar punctele nu schimbă zonele, aleile sau porțile. Un motor care vrea opriri la un punct ia nodul de alee cel mai apropiat de el (rețeta este în `map/README.md`).

### Observații despre harta existentă, lăsată neschimbată

- Conturul zonei The Fool este mai larg decât clădirea. La Balci, Sex Shop by Love Beach și două baruri cad în el, deci într-o zonă cu bilet, deși pe harta oficială par să fie în fața sălii.
- Zona `food-corner` nu este „Food Corner” din legendă. Legenda numește așa toate standurile de mâncare din complex: din cele 53 de puncte ale secțiunii, doar 23 sunt în zonă, iar 28 sunt pe promenadă, cele mai multe pe bulevardul de nord. Zona mai cuprinde 23 dintre cele 27 de magazine de pe Fashion Street. Cifrele zonei nu sunt deci cifrele „standurilor de mâncare”.
- Șirul de standuri de pe bulevardul de nord și cele din jurul terenurilor de sport nu țin de nicio zonă: timpul petrecut acolo se vede doar ca timp pe promenadă.

## 12 decembrie 2026: motorul de simulare și camera de control

**Stare:** merge cap-coadă, cu teste. O seară de 6.000 de oameni se simulează în 9 secunde, iar una de 15.000 în 22, deci motorul ține fără probleme viteza de 720×.

Ce există acum:

- **Motorul** (`src/festflow_sim/engine/`): sosiri după favoriți, cozi la porți, mers doar pe alei, grupuri care decid împreună, zone cu capacitate, aglomerație pe alei, personal, marionete, valuri adăugate de mână și incidente. Descrierea este în `README.md`.
- **Telefoanele virtuale** aplică regulile aplicației pe poziții cu eroare GPS și produc evenimentele din contract (`zone_enter`, `zone_exit`, `location`, `approach`), validate în teste cu schemele din `contracts/schemas/`. Senzorii virtuali numără toate trecerile prin cele trei porți.
- **Camera de control** (`uv run festflow-sim run`, apoi `http://127.0.0.1:8765`): harta live, setări, unelte de intervenție, inspecție și grafice. Protocolul este în `PROTOCOL.md`.
- **Trimiterea la API** (`--publish`): înregistrează telefoanele, pune ceasul evenimentului, trimite loturi de cel mult 1.000 și ține o coadă până la confirmare. La o cădere de rețea simulată, evenimentele telefoanelor așteaptă și pleacă după aceea. Este testată doar cu un API fals, pentru că ingestia din backend nu există încă.
- **Programul** zilei 3 de la Beach, Please! 2025 este în `data/lineup.toml`. Punctul din `docs/01-semifinala.md` cere toate cele patru zile, deci rămâne nebifat.
- **Patru scenarii** în `scenarios/`: seara demo (6.000 de oameni, o rețea căzută la 21:30, A$AP Rocky întârziat cu 15 minute), o seară mică, una plină cu porți lente și un teren gol pentru lucru de mână.
- **Teste:** 124 în total. Pe lângă cele 55 ale hărții: aceeași sămânță dă aceeași seară, indiferent de cum este tăiat timpul; o seară întreagă rămâne consistentă și se golește; oamenii rămân pe alei și nu depășesc viteza; regulile telefonului, verificate cu o marionetă; fiecare comandă; livrarea către API; seara de aur.

### Ce arată simulatorul despre măsurătoare

Numărul de telefoane cu vizită confirmată într-o zonă iese mai mic decât adevărul, iar diferența crește la zonele mici. În scenariul „Seară plină”, pe media a șapte momente între 21:00 și 01:10, estimarea din telefoane a ieșit cu 10 % sub adevăr în Nibiru Arena, cu 12–13 % la Hype Play și Muzeul Planetelor și cu 21–24 % la Berărie, Space Theatre și The Fool. Cauza este regula de 2 minute continue: la marginea unei zone de 40–60 m, o singură poziție căzută în afară repornește cronometrul. Imediat după un val de intrări, estimarea rămâne în urmă cu câteva minute. Backend-ul trebuie să țină cont de asta la ocuparea pe zone; camera de control arată diferența pe fiecare zonă.

### Alegeri făcute

| Alegere | De ce |
| --- | --- |
| Motor pe evenimente, fără pași de timp | Rezultatul nu depinde de viteza de redare, iar o seară întreagă se calculează în secunde |
| Camera de control este separată de panoul de staff | Arată oameni individuali și adevărul din simulare; panoul de staff arată doar agregate, din ce ajunge la backend |
| Pagina este JavaScript simplu, fără pas de build și fără nimic din internet | Merge și dacă internetul de la hackathon cade |
| O singură dependență nouă, `websockets` | Același port servește pagina și fluxul live |
| Telefonul ia o poziție la 15 secunde | Regula „două puncte consecutive în afară” are nevoie de puncte mai dese decât cele trimise la 1–2 minute |
| Senzorii trimit ferestre de 5 minute, mai scurte la viteze mici | Contractul cere cel puțin o citire la 20 de secunde reale |
| Cei 5 % care nu mai vin nu trimit niciun semnal | Corespunde stării „Neplecat” din prognoză |
| Personalul nu trimite evenimente | Nu sunt vizitatori; ar strica cifrele |
| Capacitățile, popularitatea artiștilor și duratele șederilor | Presupuneri pentru demo, ușor de schimbat din setări și din `data/lineup.toml` |

### De hotărât sau de făcut de către echipă

- **Backend, blochează legarea:** la 12 decembrie, ora 13:30, backend-ul din `main` are `POST /v1/location-events`, dar îi lipsesc `PUT /v1/simulation/clock`, `POST /v1/simulation/devices` și `POST /v1/sensor-readings`. Simulatorul pune întâi ceasul și înregistrează telefoanele, deci cu `--publish` rămâne să reîncerce până apar aceste trei apeluri; evenimentele unor telefoane neînregistrate ar fi oricum respinse.
- **Backend:** când există cele trei apeluri, de rulat simulatorul cu `--publish` pe backend. Rămâne de făcut citirea țintelor marionetelor din `GET /v1/simulation/puppets`, ca marioneta să poată fi trasă și din panoul de staff.
- **Backend:** `POST /v1/simulation/reset` este apelat la repornirea rulării doar cu `--publish --reset-api`, ca să nu șteargă din greșeală datele altcuiva de pe serverul comun. Fără el, vizitele rămase deschise din rularea veche rămân în backend.
- **Backend:** cât simularea stă în pauză, senzorii virtuali nu trimit nimic, deci după 60 de secunde reale apar cu `no_data`. Ceasul evenimentului stă pe loc și o fereastră de zero secunde nu este o citire validă.
- **Contracte** (PR separat): în `contracts/`, „Scena centrală” este dată ca nume de scenă pentru `arena`, iar pe hartă este zona separată `scena-centrala`. Întrebarea din demo despre „Scena centrală” va primi cifra altei zone decât cea din panou.
- **Harta:** aleea de sud trece la 5–9 m de The Fool, Arena și Hype Play, deci telefoanele celor care merg pe ea raportează uneori poziții în zone cu bilet. Camera de control le numără la „Fals”.

### Verificarea independentă a motorului

O verificare independentă, cu context curat, a rulat mii de comenzi la întâmplare pe mai multe scenarii și semințe, a recitit fluxul de evenimente telefon cu telefon și a recalculat cifrele din pagină din starea brută. Evidențele motorului au rezistat la tot: nicio verificare de consistență picată și nicio excepție. A găsit însă două defecte grave în trimiterea către API și câteva de comportament. Toate sunt reparate și au teste, iar a doua trecere a verificării le-a confirmat reparate, fără regresii:

| Defect | Reparația |
| --- | --- |
| Repornirea în timp ce un lot era pe drum ștergea din coadă evenimentele rulării noi | Loturile poartă numărul rulării; un lot vechi nu mai scoate nimic din coada nouă |
| Cu `--publish`, seara ieșea alta decât fără, și depindea de viteza de redare | Id-urile evenimentelor au generator propriu, separat de cel al deciziilor |
| La viteze mari, evenimentele scăpau în timpul căderii de rețea | Coada offline este acum în motor, pe timpul simulat |
| Oamenii stăteau la coadă ore întregi la poarta închisă a Arenei sau la Arena plină | O poartă închisă face zona de neales; cine o găsește plină sau închisă își schimbă planul |
| Cei trimiși spre ieșire rămâneau blocați dacă poarta lor se închidea | Își aleg altă poartă deschisă; dacă nu e niciuna, așteaptă și pleacă la prima deschisă |
| Marioneta apărea în afara zonei și lipsea din numărul de telefoane | Zona marionetei vine din geometrie, iar telefonul ei intră la numărătoare |
| După o repornire, evenimentele rulării noi puteau pleca înaintea înregistrării telefoanelor ei | Fiecare trecere de trimitere o ia de la capăt la o rulare nouă: golire (dacă e cerută), ceas, telefoane, senzori, evenimente |
| O cădere de rețea încă activă la sfârșitul serii își păstra evenimentele | La 06:30 căderea se încheie și coada offline pleacă |
| Loturile refuzate cu 404 sau 409 erau aruncate | Se aruncă doar cele cu 422, ca în contract |
| O comandă refuzată aplica totuși câmpurile valide; id-uri cu tip greșit dădeau eroare internă | Comenzile validează tot înainte să schimbe ceva |
| Puncte de locație trimise înainte de confirmarea intrării în perimetru; goluri de până la 135 s | Punctele pleacă doar după confirmare, la 60–120 s |
| Arena putea trece cu câțiva oameni peste capacitate; cei întârziați intrau și după închidere | Capacitatea se verifică din nou la trecerea porții; după 06:00 nu mai intră nimeni din scenariu |

Rămase cum sunt, cu bună știință: senzorii tac în pauză (vezi mai sus), iar cifrele „în 5 minute” acoperă cinci minute întregi plus minutul în curs.

### Găsit la a doua verificare a hărții

Verificarea independentă a hărții refăcute a trecut, fără blocaje. Rămân de reparat: testul de dus-întors pică dacă ancora se mută (rotunjirea la 7 zecimale față de toleranța de 1 cm), testul de așezare acceptă o hartă deplasată cu 40 m, iar exemplele din `contracts/` pomenesc încă nume și id-uri din prima hartă. Imaginea hărții oficiale este acum în `.gitignore`.

### Ce urmează

1. Rularea pe backend-ul real, cu `--publish`, imediat ce există ingestia.
2. Marioneta trasă din panoul de staff.
3. Programul complet, pe patru zile, dacă backend-ul îl cere din același fișier.
4. Reparațiile de la verificarea hărții.

## 12 decembrie 2026: harta mutată în `map/`

**Stare:** gata. La cererea echipei, harta comună a ieșit din `simulator/` într-un director propriu la rădăcina repo-ului, ca celelalte componente să o poată folosi fără să intre în simulator.

- `map/demo-map.geojson` este fișierul de folosit; lângă el stau sursa (`demo-map.toml`), desenul (`demo-map.svg`) și documentația (`map/README.md`: zonele, formatul, cine o folosește și cum, regulile, cum se schimbă).
- Unealta `festflow-sim map build` și testele au rămas în `simulator/` și scriu în `map/`. Variabila `FESTFLOW_MAP_DIR` schimbă locul, de exemplu în Docker.
- Conținutul hărții nu s-a schimbat: fișierele generate sunt identice octet cu octet.
- De reparat într-un PR de contracte: `contracts/README.md` (rândul despre zone) și `contracts/openapi.yaml` (descrierea `ZoneProperties`) pomenesc încă vechea cale, `simulator/data/demo-map.geojson`.

## 12 decembrie 2026: harta refăcută după harta oficială

**Stare:** gata, cu teste. Prima variantă a hărții (mai jos) era inventată după descrierea din documentație și nu semăna cu locul real. Echipa a adus harta oficială NIBIRU 2026, iar harta demo a fost refăcută după ea.

Ce s-a schimbat:

- **Sursa.** Zonele, intrările și aleile au fost trasate peste harta oficială la rezoluție mare (`nibiru.net/harta`, 3840 × 2016 px) și trecute în metri în `map/demo-map.toml`. Scara, 0,296 m pe pixel, vine din distanța reală dintre cele două intrări.
- **Așezarea pe glob.** Harta stă peste conturul real al complexului din OpenStreetMap, cu accesul Vest drept ancoră și o rotire de 20°. Acoperirea dintre conturul hărții și cel real este de 74 % (raport intersecție/reuniune): desenul oficial este stilizat și cu circa 13 % mai mare decât terenul (233.000 m² față de 205.000 m²).
- **Zonele.** Nouă zone după legenda oficială: Nibiru Arena (A), Scena centrală (B), Berăria (C), The Fool (D), Hype Play (E), Parcul de distracții (F), Muzeul Planetelor (G), Space Theatre (I) și Food Corner. Tabelul este în `map/README.md`.
- **Promenada nu mai este o zonă.** Pe harta oficială, promenada este tot complexul cu acces liber, nu o fâșie. Ce este în perimetru și în afara zonelor este promenadă. Tipul de zonă `promenade` a dispărut.
- **Porțile.** Cele două intrări în complex stau pe perimetru și au `zone_id: "perimetru"`; poarta Arenei ține de `arena`.
- **Id-uri păstrate pentru contracte.** Contractele din `main` dau ca exemple id-uri din prima hartă. Unde există un corespondent, id-ul a rămas: `arena`, `sala-comedie` (The Fool), `loc-joaca` (Hype Play), `beraria`, `parc-distractii`, `poarta-vest`, `poarta-est`, `poarta-arena` și senzorii lor. Au dispărut `promenada`, `zona-mancare`, `terasa-baruri` și `targ`.
- **Aleile.** Bulevardul de nord, bulevardul de est, axa centrală, aleea de vest și aleea de sud, plus alei scurte spre fiecare zonă: 32 de noduri, 33 de segmente.
- **Regula de distanță.** Distanța minimă între zone a scăzut de la 15 m la 8 m, pentru că locațiile reale sunt apropiate. Cele mai strânse perechi: The Fool și Space Theatre (8 m), Arena și Muzeul Planetelor (9 m).
- **Teste.** 55 de teste; cele legate de așezare verifică acum poziția relativă a zonelor de pe harta oficială, drumurile și rotirea de 20°.

### Întrebări lămurite cu echipa

**Fiecare componentă își pune propria logică peste hartă? Și aspectul?** Da. Harta este doar date comune, iar logica și aspectul rămân ale fiecărei componente: aplicația iOS află zona și aplică regulile de vizită, backend-ul calculează vizite și ocupare, panoul colorează și filtrează, simulatorul plimbă telefoanele pe alei. Fișierul nu conține culori sau stiluri. Singura logică repetată este „în ce zonă cade un punct”, care trebuie să dea același răspuns peste tot. Tabelul complet este în `map/README.md`, secțiunea „Cine folosește harta și cum”.

**De ce nu arăta prima hartă ca Nibiru?** Fusese inventată după descrierea din documentație, fără planul oficial. Echipa a adus harta oficială (`simulator/harta_nibiru.jfif`, 764 × 401 px, prea mică pentru legendă), iar varianta la rezoluție mare a fost luată de pe `nibiru.net/harta`.

### Alegeri făcute

| Alegere | De ce |
| --- | --- |
| Nouă zone, nu toate locațiile din legendă | Terenurile de sport, roata panoramică, rollerul, șirul de standuri de pe bulevardul de nord și magazinul sunt sub 40 m sau lipite de alte zone. Rămân promenadă. |
| „Scena centrală” este Nibiru Central Stage, zonă cu acces liber | Așa este pe harta oficială. Programul cu bilet (Main Stage) se ține în Nibiru Arena. |
| Numele oficiale ale locațiilor, fără sponsori | Echipa Nibiru își recunoaște locațiile; mărcile partenerilor nu au ce căuta într-un demo. |
| Capacitățile zonelor | Presupuneri pentru demo. Arena are 30.000 și Berăria 1.000, cifrele publice. |
| Toți cei trei senzori sunt marcați virtuali | Nu se știe încă la ce poartă stă senzorul real. |
| Imaginea hărții oficiale nu este în repo | Este materialul Nibiru; în repo intră doar reconstituirea. `simulator/harta_nibiru.jfif` a rămas necomis. |

### De hotărât de către echipă

- La ce poartă stă senzorul real (se schimbă `virtual` la acel senzor).
- Unde se ancorează harta la demo: pe locul real (acum) sau lângă hackathon.
- Dacă zonele apropiate (The Fool, Space Theatre, Food Corner) trebuie unite: la 8–9 m distanță, eroarea GPS de 5–15 m va muta uneori un telefon în zona vecină, iar regulile de confirmare a vizitei trebuie să ducă greul.
- Pentru contracte (PR separat în `main`): tipul de zonă `promenade` nu mai este folosit de nicio zonă, iar exemplul `contracts/examples/location-events/batch.json` pomenește zona `terasa-baruri`, care nu mai există.
- Aplicația iOS are date de probă cu o zonă `promenada`; când trece pe harta reală, promenada este perimetrul.

### De știut pentru motorul de simulare

- Niciun nod al grafului nu stă în interiorul unei zone: nodurile de intrare sunt pe marginea zonei. Motorul trebuie să ducă singur telefoanele în interior, cât mai departe de margine.
- Un punct aflat exact pe o margine poate cădea de oricare parte la `zone_at` și `in_perimeter`.
- Sosirile din afară (inelele de la 5 la 1 km) nu au drumuri pe hartă; parcarea, stația de autobuz și gara sunt la vest de calea ferată, în afara perimetrului.

### Ce urmează

1. Motorul de simulare (taskul 7): mers pe graful de alei, timp accelerat, comportament după favoriți, eroare GPS. Are nevoie de formatul evenimentelor din `contracts/`; până atunci lucrează cu un model intern.
2. Programul Beach, Please! 2025 ca fișier de date (cealaltă jumătate a taskului 4).
3. Senzorii virtuali (taskul 17) și scenariul de aur (taskul 18).

## 12 decembrie 2026: prima hartă demo (înlocuită)

Prima variantă: un dreptunghi de 650 × 300 m cu o promenadă de 44 m pe mijloc și opt zone de o parte și de alta, inventată după descrierea din `docs/09`, fără planul oficial. A adus uneltele care au rămas: sursa în metri, proiecția metri ↔ WGS84, validarea regulilor, exportul și importul GeoJSON, desenul și comenzile `festflow-sim map build` și `map check`. Un verificator cu context curat a recalculat independent distanțele din GeoJSON (abatere maximă 1,6 cm), iar lipsurile găsite în validare și în teste au fost reparate.
