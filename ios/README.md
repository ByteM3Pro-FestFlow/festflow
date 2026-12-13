# Aplicația iOS FestFlow

SwiftUI, doar iPhone, iOS 17+. Cinci file: festivalurile, de unde se alege un festival și se cumpără biletul, biletul, programul cu artiștii favoriți, harta și „Festivalul tău”, statisticile vizitatorului spuse ca o poveste pe tot ecranul.

Toate comenzile de mai jos se rulează din directorul `ios/`.

## Pornire

Ai nevoie de Xcode 26 sau mai nou și de XcodeGen (`brew install xcodegen`).

```bash
xcodegen generate && open FestFlow.xcodeproj
```

`FestFlow.xcodeproj` și fișierele `Info.plist` se generează din `project.yml` și nu intră în Git. Rulează din nou `xcodegen generate` după ce adaugi, muți sau ștergi fișiere.

În Simulator camera nu poate scana, deci codul biletului se scrie de mână. Fără server merg codurile din catalog: `FF-DEMO-2026` pentru evenimentul demo, `FF-NEON-2027` și `FF-FOC-2027` pentru festivalurile inventate. Cu server, un bilet rămâne al primului telefon care îl înregistrează, deci fiecare telefon are codul lui: `FF-DEMO-2026` sau unul dintre `FF-DEMO-0001` … `FF-DEMO-0100`.

## Festivaluri și cumpărarea biletului

Fila „Festivaluri” arată catalogul. Vizitatorul deschide un festival, îi vede programul și biletele, îl alege ca să-și pună favoriții din fila „Program” și poate cumpăra un bilet. Toată partea aceasta stă în spatele lui `FeatureFlags.ticketShop`; cu el oprit, aplicația rămâne cu patru file și biletul se adaugă doar cu codul.

- **Plata este simulată.** Nu se cer date de card și nu se plătește nimic. Fără server, vizitatorul primește biletul demo al festivalului. Cu server, aplicația ia un bilet liber dintre `FF-DEMO-0001` … `FF-DEMO-0100` și îl leagă de telefon, exact ca la scanare; serverul nu vinde bilete.
- **Un bilet pe telefon.** Biletul cumpărat îl înlocuiește pe cel de dinainte.
- **Festivalul ales.** Programul și favoriții țin de festivalul de pe bilet sau, fără bilet, de cel ales din catalog. Favoriții se păstrează pe fiecare festival; cei aleși înainte de bilet rămân pe telefon și pleacă la server odată cu el.
- **Catalogul** este `Resources/festivals.json`: textul, ilustrația, biletele cu prețuri și codul demo ale fiecărui festival. Prețurile sunt inventate. Cu server, lista vine de la `GET /v1/events` (în demo, un singur eveniment), iar prezentarea și biletele tot din acest fișier, pentru că în contract nu există.
- **Un festival nou în datele demo:** un fișier de program în `Resources/`, în formatul lui `beach-please-2025.json`, o intrare în `festivals.json` și o copertă în `Assets.xcassets/Illustrations`. „Nopți de Neon” și „Foc de Tabără” sunt inventate cu totul, cu artiști care nu există.

## Schimbarea direcției vizuale

Aplicația are o singură temă, aceeași cu a panourilor web. Valorile ei stau în `design/tokens.json`; `node design/build.mjs` generează din el `design/generated/DesignTokens.swift`, pe care aplicația îl compilează direct (`project.yml`). O culoare, o rază sau o distanță se schimbă acolo, nu în `ios/`.

Ecranele nu își scriu propriile culori, colțuri, litere sau desene. Tot ce folosesc vine din `FestFlow/Design/`:

| Unde | Ce ține |
| --- | --- |
| `Theme.swift` | Culorile pe temă deschisă și închisă, colțurile (`Theme.Radius`), distanțele (`Theme.Space`), cele opt roluri de text (`.textRole(_:)`), rolurile de afiș ale poveștii (`.poster(_:)`) și paletele ei (`StoryPalette`) |
| `Symbols.swift` | Numele pictogramelor SF Symbols, câte una pentru fiecare sens |
| `Buttons.swift` | Butoanele: principal, secundar, legătură, distructiv, cu starea „se încarcă”, și butoanele doar cu pictogramă |
| `Components.swift` | Cardul, rândul de listă, titlul de secțiune, separatorul, eticheta pastilă, bara subțire, prețul, coperta de festival |
| `States.swift` | Stările de încărcare, goale și de eroare |
| `ScreenTitle.swift` | Titlul mare al unei file, cu eticheta „Date simulate” la dreapta |
| `NightPicker.swift` | Selectorul de seară din „Program” și „Festivalul tău” |
| `Motion.swift` | Mișcarea și vibrațiile: durate și arcuri (`Theme.Motion`), vibrațiile după sensul lor (`Theme.Haptic`), starea apăsată, tranzițiile |
| `Assets.xcassets` | Copertele festivalurilor (`cover-…`, 800 × 500) și desenele stărilor goale (`spot-…`, cu variantă deschisă și închisă), ca SVG; iconița, culoarea de accent și fundalul ecranului de lansare |

Litera de afiș rămâne în trei locuri: cadrele poveștii, cardul care pornește povestea și numele festivalului de pe bilet. Restul e litera sistemului.

`ThemeUsageTests` pică dacă un fișier din `Features/` sau `Location/` scrie o culoare, o mărime de literă, o rază sau o distanță direct. Excepțiile sunt în test, cu motivul lor: cadrele poveștii și afișul, unde textul e desenat ca imagine.

Mișcarea urmează ghidurile Apple (Human Interface Guidelines): are un rost, e scurtă, nu ține omul în loc și nu e singurul fel în care se transmite ceva. Cu „Reducere mișcare” pornit, piesele din `Motion.swift` trec singure pe o estompare scurtă, deci ecranele nu verifică setarea. Un ecran nu scrie durate, arcuri sau vibrații proprii.

Un desen se înlocuiește punând alt SVG cu același nume. Numele desenelor de stare sunt în `Illustration` (`Components.swift`); ale copertelor, în `festivals.json`. Dacă un desen lipsește, în locul lui apare o suprafață colorată. Catalogul de imagini acceptă doar SVG simplu: forme, trasee și degradeuri, fără text, filtre, măști sau CSS.

### Un ecran anume, pentru capturi

În Simulator, construcția de depanare deschide direct un ecran cu argumente de lansare (`xcrun simctl launch <dispozitiv> <bundle id> -FFTab map`):

| Argument | Ce face |
| --- | --- |
| `-FFReset YES` | Pornește fără bilet, favoriți și festival ales |
| `-FFTab discover\|ticket\|lineUp\|map\|recap` | Fila deschisă |
| `-FFTicket FF-DEMO-2026` | Înregistrează biletul |
| `-FFChoose <festival>` | Alege festivalul din catalog |
| `-FFFavourites a,b` | Pune favoriții |
| `-FFFestival <festival>` | Deschide pagina festivalului |
| `-FFPurchase YES`, `-FFPurchaseState done\|failed\|buying` | Deschide cumpărarea, într-o stare anume |
| `-FFLocation YES` | Deschide explicația localizării |
| `-FFZone <zonă>` | Alege o zonă pe hartă |
| `-FFPlaces <categorie>`, `-FFPlace <loc>`, `-FFPlaceList YES` | Harta cu filtrul de locuri, cu un loc ales sau cu lista de locuri deschisă |
| `-FFColoring crowding`, `-FFInterests <activare>` | Harta după aglomerație și activările, doar cu server |
| `-FFStory opening\|time\|topArtist\|ranking\|favourites\|zones\|night\|profile\|summary` | Deschide povestea la un cadru; `favourites` cere și `-FFFavourites` |

Capturile de rezervă sunt în `capturi/`.

## Adresa API-ului

Implicit `https://api.andreinita.com`, din `Config/Base.xcconfig`. Pentru un server local, copiază `Config/Local.xcconfig.example` ca `Config/Local.xcconfig` și păstrează doar ce schimbi; fișierul nu intră în Git. Tot acolo se pun altă echipă de semnare și alt bundle ID.

## Cu sau fără server

Aplicația ia datele de la API doar dacă are un token. Fără el merge cu datele demo din ea, deci se poate arăta și fără rețea.

Tokenul este `MCP_TOKEN` din `infra/.env` de pe server, același pentru tot demo-ul. Pune-l în `Config/Local.xcconfig`, pe linia `API_TOKEN = `, și construiește din nou. Ajunge în aplicația instalată, deci nu o dați altcuiva.

Cu server, la fiecare pornire aplicația confirmă telefonul și biletul și trimite favoriții. Așa ajung acolo și cele alese înainte, și cele pierdute dacă baza de date a fost refăcută. Golirea serii (`POST /v1/simulation/reset`) șterge telefoanele virtuale, deci și iPhone-ul mutat pe hartă, cu biletul și favoriții lui. Telefonul află asta din răspunsul `unknown_device` la un eveniment de localizare, trimis din incintă sau de pe drum spre ea, și trimite singur din nou telefonul, biletul și favoriții, o dată pentru fiecare golire. Cât nu pleacă niciun eveniment de localizare, prima salvare a favoriților de după golire nu reușește, iar în Program apare „Ordinea e salvată doar pe telefon”. Biletul și favoriții revin apoi la „Trimite din nou”, la deschiderea filelor Bilet, Program sau „Al tău” ori la următoarea pornire. „Festivalul tău” rămâne gol până când serverul calculează statisticile vizitatorului (`getVisitorStats` din contract).

## Aplicația demo, de arătat oamenilor

Schema `FestFlowDemo` construiește „FestFlow Demo”: aceleași ecrane, dar pline de la prima pornire. Are biletul înregistrat, șase favoriți aleși, harta și povestea completă. Nu cere server, token, scanare sau localizare.

- **Pornire:** în Xcode alege schema `FestFlowDemo` și apasă Run, în Simulator sau pe telefon. Pașii pentru telefon sunt cei de la „Instalarea pe un iPhone”, fără ultimul.
- **Stă lângă aplicația obișnuită:** are alt bundle ID (`$(APP_BUNDLE_ID).demo`) și alt nume.
- **Între două persoane:** închide aplicația din comutatorul de aplicații și deschide-o din nou. Biletul și favoriții revin la starea de început; permisiunea de localizare, dacă a fost dată, rămâne.
- **Folosește mereu datele din ea**, chiar dacă `API_TOKEN` e pus în `Config/Local.xcconfig`. Nici adresa, nici tokenul nu ajung în aplicație.
- **Fără internet** merge tot, dar străzile de sub zone vin de la Apple Maps. Deschide Harta o dată cu internet înainte de demo; altfel zonele apar pe un fundal simplu.

Starea de început este în `AppModel.demo()`, iar favoriții în `SampleFestivalService.favouriteIDs`. Dacă schimbi vizitele sau favoriții, `DemoStateTests` verifică dacă se mai potrivesc între ele.

## Clientul API

Codul din `Packages/APIClient/Sources/APIClient/Generated` se generează din `contracts/openapi.yaml` și nu se editează. După o schimbare de contract:

```bash
scripts/generate-api.sh
```

Cu `--check`, scriptul spune doar dacă este la zi. Prima rulare descarcă generatorul și durează câteva minute; cine doar construiește aplicația nu are nevoie de el.

## Teste

```bash
python3 -m unittest discover -s scripts
```

```bash
for p in LocationCore SyncQueue APIClient; do swift test --package-path Packages/$p || break; done
```

```bash
xcodebuild test -project FestFlow.xcodeproj -scheme FestFlow -destination 'platform=iOS Simulator,name=iPhone 18 Pro'
```

```bash
xcodebuild test -project FestFlow.xcodeproj -scheme FestFlowDemo -destination 'platform=iOS Simulator,name=iPhone 18 Pro'
```

## Instalarea pe un iPhone

1. Leagă telefonul cu cablu și apasă „Trust” / „Ai încredere” pe el.
2. Pe telefon: Setări, Intimitate și securitate, Mod Dezvoltator, pornit. Telefonul repornește. Opțiunea apare abia după ce telefonul a fost legat la un Mac cu Xcode.
3. În Xcode: Settings, Accounts, contul Apple al echipei din `Config/Base.xcconfig`. Pentru alt cont, pune `DEVELOPMENT_TEAM` și `APP_BUNDLE_ID` în `Config/Local.xcconfig` și rulează `xcodegen generate`.
4. Alege telefonul ca destinație și apasă Run. Cu un cont Apple gratuit, la prima pornire mergi pe telefon la Setări, General, VPN și gestionare dispozitiv și aprobă dezvoltatorul; aplicația expiră după 7 zile.
5. În aplicație: Harta, „Vezi unde ești pe hartă”, Continuă, apoi în cererea iOS „Permiteți în timpul utilizării aplicației”, cu „Localizare precisă: Da”. Pasul al doilea: „Permite „Întotdeauna””, apoi „Schimbați la permisiune permanentă”. „Permiteți o dată” nu ajunge. Cererea pentru „Întotdeauna” apare o singură dată; dacă ai refuzat-o, schimbi din Setări, Aplicații, FestFlow, Localizare.

## iPhone-ul mutat pe hartă

În demo, „iPhone 1” se trage pe harta din panou, iar telefonul crede că a ajuns acolo. Puntea rulează pe Mac-ul la care este legat telefonul, cu aplicația deja pornită o dată pe el, cu `API_TOKEN` configurat:

Pentru toate telefoanele legate, o singură comandă, fără argumente:

```bash
scripts/demo-iphones.py
```

- Citește adresa serverului și tokenul din `Config/Local.xcconfig`, fișierul cu care a fost construită aplicația, deci telefonul și puntea vorbesc cu același server. Pentru serverul public: `API_BASE_URL = https:/$()/api.andreinita.com` și `API_TOKEN` de pe server.
- Fiecare iPhone legat primește un nume stabil („iPhone 1”, „iPhone 2”, …), ținut în `~/.festflow/iphones.json`, și apare cu el pe harta de la `/live`. Îl muți trăgându-l pe hartă, din orice browser deschis pe același server.
- Un telefon legat mai târziu este prins singur, în câteva secunde. Cablul este calea sigură: mutarea locației trece prin Xcode, iar prin Wi-Fi merge doar cât timp telefonul rămâne în aceeași rețea cu Mac-ul.
- Un telefon nou: construiește și instalează aplicația pe el, pornește-o o dată, permite localizarea „Întotdeauna” și introdu un cod de bilet.

O singură punte, pornită de mână:

```bash
API_BASE_URL=https://api.andreinita.com API_TOKEN=... scripts/iphone-bridge.py --device <udid> --label "iPhone 1"
```

- UDID-ul este în `xcrun devicectl list devices`. Pentru Simulator: `--simulator <udid>`.
- Aplicația trimite singură evenimentele, dacă localizarea este permisă. `--send-events` le trimite în locul ei și se folosește doar cu o versiune fără urmărire, altfel ar sosi de două ori.
- Biletul se înregistrează în aplicație. `--ticket` dă unul telefonului care nu are.
- Al doilea telefon: încă o punte, cu `--label "iPhone 2"`.
- **Notificarea de demo, la cerere:** marioneta din `GET /v1/simulation/puppets` are un contor `notify_sequence`, care crește când operatorul apasă butonul de notificare din panou. Puntea ține minte prima valoare văzută, fără să facă nimic, iar la fiecare creștere trimite telefonului, o singură dată, notificarea Darwin `com.andreinita.festflow.demo.activare` (prin cablu: `xcrun devicectl device notification post --device <udid> --name <nume>`; în Simulator: `xcrun simctl spawn <udid> notifyutil -p <nume>`). Un server mai vechi nu trimite câmpul și atunci nu se întâmplă nimic; după golirea serii contorul pornește iar de la 0. La semnal, aplicația arată notificarea locală despre activarea cea mai apropiată de unde e telefonul acum („Red Bull e la 1,2 km de tine”), oricât de departe ar fi, cu aceeași apăsare care deschide harta și același rând sub hartă când notificările nu sunt permise. Semnalul nu trece prin regula activărilor din apropiere, deci nu consumă limitele ei (o dată pe seară, una la 10 minute). Merge cât aplicația rulează, în față sau în fundal cu localizarea pornită, și stă în spatele `FeatureFlags.demoNotification`.
- Ctrl+C redă telefonului locația adevărată. Dacă puntea a fost oprită forțat: `xcrun devicectl device simulate location clear --device <udid>`.

Telefonul devine marionetă, deci apare în date ca simulat. Verificată cap-coadă în Simulator; pe un iPhone fizic încă nu.

## Cum e împărțit codul

| Unde | Ce ține |
| --- | --- |
| `Packages/LocationCore` | Puncte, poligoane, în ce zonă cade o citire. Swift pur, fără iOS. |
| `Packages/SyncQueue` | Evenimentul care așteaptă trimiterea și protocolul cozii, cu o variantă în memorie. |
| `Packages/APIClient` | Adresa API-ului și, după ce `contracts/` ajunge în `main`, clientul generat. |
| `FestFlow/Services` | `FestivalService`, protocolul din spatele ecranelor, `SampleFestivalService`, cu datele demo, `APIFestivalService`, peste clientul generat, și `FestivalCatalog`, catalogul din aplicație. |
| `FestFlow/Features` | Ecranele: `Discover` (catalogul și pagina unui festival), `Purchase`, `Ticket`, `LineUp`, `VenueMap`, `Recap`. |
| `FestFlow/App/DebugLaunch.swift` | Argumente de pornire pentru capturi în Simulator, doar în varianta de dezvoltare: deschid o filă, pun un bilet, aleg un festival. Lista lor e în fișier. |
| `FestFlow/Location` | Permisiunea de localizare, în doi pași, motorul de localizare și notificarea despre activările din apropiere. |
| `FestFlow/Design` | Direcția vizuală: `Theme.swift`, `Motion.swift` și `Components.swift`. Nicio culoare nu se scrie în altă parte. Vezi „Schimbarea direcției vizuale”. |

### Localizarea

`FestFlow/Location/LocationEngine.swift` leagă Core Location de reguli, coadă și server. Merge doar cu server, cu permisiunea dată și în zilele evenimentului, pe ceasul lui (`GET /v1/clock`).

| Treaptă | Când | Ce pornește |
| --- | --- | --- |
| Departe | Bilet și permisiunea „Întotdeauna” | Schimbările mari de poziție; la fiecare kilometru de la 5 la 1 km pleacă distanța și ora sosirii după Apple Maps |
| Aproape | Permisiunea „Întotdeauna” | Cercul din jurul incintei (`CLMonitor`), care trezește aplicația și din fundal |
| În incintă sau cu aplicația deschisă | Orice permisiune, cu localizare precisă | Poziții continue, din care `VisitTracker` scoate intrările, ieșirile și câte un punct pe minut al serii |

- Regulile sunt în `LocationCore` (`VisitTracker`, `ApproachTracker`), fără iOS, deci se testează pe Mac.
- O ieșire se confirmă doar la a doua poziție din afară, niciodată la o bătaie de ceas, și poartă ora și locul ultimului moment dinăuntru. Așa rămâne corectă și când aplicația a fost oprită și repornită în altă parte.
- Punctele pleacă o dată pe minut al serii, cel mult unul pe secundă reală, și pe loc la un salt de peste 30 m făcut imposibil de repede (telefonul mutat în demo). După 2 minute reale fără o poziție bună nu mai pleacă niciunul.
- Pragurile de distanță se anunță doar pe drumul spre incintă: niciunul după ce telefonul a fost înăuntru în seara aceea și niciunul cât distanța crește.
- Coada este un fișier, `Application Support/Localizare/coada.jsonl`. Un eveniment iese din ea abia după răspunsul serverului, deci rezistă la lipsa rețelei și la oprirea aplicației. O scriere eșuată se reîncearcă (`EventWriter`). Vizita în curs se păstrează în `stare.json`, cu ultimul moment dinăuntru, scris cel puțin o dată pe minut al serii.
- Dacă serverul nu mai arată ce a confirmat telefonul (seara golită și repornită, bază de date refăcută), telefonul își anunță din nou locul. Cele trei semne sunt în `docs/05-localizare-geofencing.md`, „Când serverul uită telefonul”.
- În afara incintei nu se înregistrează poziții. Cine nu are bilet nu trimite nimic până nu intră.
- Sub o locație simulată (Simulator, iPhone-ul mutat pe hartă) un telefon care stă pe loc poate primi poziția o singură dată. După 20 de secunde de liniște motorul o cere din nou, iar cât o ieșire își așteaptă a doua poziție, după 2,5 secunde.
- La prima pornire a fiecărui proces, în afara serilor de eveniment, se opresc și supravegherile rămase de la o pornire anterioară.
- Din Simulator: `xcrun simctl location <udid> set 43.966086,28.641551` pune telefonul în Berărie.

### Locurile de pe hartă

Harta arată toate cele 177 de puncte de interes din harta comună (`map/demo-map.geojson`), aceleași ca pe harta simulatorului, plus cele patru porți și aleile: mâncare, băuturi, activări, experiențe, magazine, servicii, toalete, medical și intrări.

- **De unde vin:** din fișierul pus în aplicație (`MapPlace.bundled`, `MapPath.bundled`), până când serverul servește `GET /v1/events/{event_id}/pois`. Lista „Mă interesează” ia activările din aceleași locuri. Un festival din alt loc nu primește locurile de la Nibiru.
- **Pe harta întreagă** locurile sunt puncte. De aproape (sub 220 m lățime de hartă) devin marcaje cu pictograma categoriei, care se apasă. Marcajele au o singură culoare, ca să nu se confunde cu zonele; categoria se citește din pictogramă.
- **Filtrul** de deasupra hărții arată o singură categorie și potrivește harta pe locurile ei; atunci locurile sunt marcaje și de departe, mai mici.
- **Locul ales** își arată numele pe hartă, iar sub hartă categoria și unde e: numele zonei sau, pe promenadă, zona cea mai apropiată („Promenadă, lângă Berăria Nibiru”). La o activare apare și coada de acum, când serverul o dă.
- **„Caută”** deschide lista tuturor locurilor, pe categorii, cu căutare după nume, brand sau categorie, fără diacritice. Un loc apăsat se alege pe hartă.
- Locurile nu sunt geofence-uri și nu produc evenimente: nimic din ce apasă omul aici nu pleacă de pe telefon.
- Pentru capturi în Simulator: `-FFTab map -FFPlaces food`, `-FFTab map -FFPlace partener-essence`, `-FFTab map -FFPlaceList YES`.

### Aglomerația pe hartă

Deasupra hărții, comutatorul „Zone / Aglomerație” schimbă ce spun culorile: accesul (cu bilet sau liber) ori cât de aglomerată este fiecare zonă față de celelalte, adică unde ar ajunge vizitatorul mai repede.

- **Datele** vin de la `GET /v1/events/{event_id}/occupancy` (`getOccupancy`), prin `FestivalService.crowding()`: pe zonă, oamenii estimați și încărcarea (oameni împărțiți la capacitate). Sunt doar totaluri de grup; telefonul nu trimite nimic în plus.
- **Treptele hărții compară zonele între ele** (`RelativeCrowdLevel.levels(of:)` din `LocationCore`, lângă `CrowdLevel`). Capacitățile hărții demo sunt mari față de publicul serii (arena are 30.000 de locuri pentru 6.000 de oameni simulați), deci cu praguri fixe aproape totul ar rămâne „Liber” toată seara. Partea unei zone este încărcarea ei împărțită la cea mai mare încărcare de acum: sub o treime „Liber” (verde), sub două treimi „Moderat” (galben), altfel „Aglomerat” (portocaliu), iar zona cu cea mai mare încărcare este „Cea mai aglomerată acum”. Cât cea mai mare încărcare e sub 5 %, toate zonele sunt „Liber”.
- **Avertismentele absolute câștigă:** de la 80 % din capacitate „Aproape plin” (roșu), de la 100 % „Plin” (roșu închis), ca în panoul web (`web/src/lib/incarcare.ts`).
- **Niciodată doar culoare:** fiecare zonă are pe hartă simbolul și cuvântul treptei, legenda le repetă, iar rândul zonei alese spune și oamenii estimați, când serverul îi arată.
- **Sub 10 telefoane** serverul ascunde cifra, deci în zonă nu e aproape nimeni: zona apare în cel mai deschis verde, cu „Liber, aproape nimeni”, fără nicio cifră. Doar o zonă fără capacitate sau despre care serverul nu spune nimic rămâne gri, cu „Fără date”.
- **Anunțul „Mă interesează”** folosește în continuare treptele absolute (`CrowdLevel`: „Liber” sub 50 %, „Se umple” până la 80 %) și `CrowdSignal`; comparația între zone este doar pentru hartă.
- **Reîmprospătare:** la 15 secunde cât fila Harta este pe ecran și aplicația în față, și imediat la întoarcere. La o eroare rămâne ultimul răspuns.
- Legenda spune „Comparat cu cea mai aglomerată zonă de acum · orientativ” și, pentru o seară simulată, „· date simulate”.
- Fără server (datele din aplicație, „FestFlow Demo”) comutatorul lipsește.
- Pentru capturi în Simulator: `-FFTab map -FFColoring crowding`.

### Activările care te interesează

Sub hartă, rândul „Activări care te interesează” deschide lista celor 23 de activări ale partenerilor, cu numele, brandul și zona. Vizitatorul marchează „Mă interesează” și, dacă vrea, un interval din seara aceasta, din sfert în sfert de oră. Când una e mai liberă și destul de aproape, primește o notificare locală: „Essence e mai liber acum · 3 min de mers”.

- **Alegerile** (`ActivationInterests`) stau doar pe telefon, în `UserDefaults`, pentru o singură seară. Nu pleacă la server și nu promit nimic în schimb.
- **Regula** este `InterestNudges`, în `LocationCore`. Anunță doar dacă: vizitatorul e în incintă, cu poziție precisă de cel mult două minute; ora serii e în intervalul ales (sau oricând, fără interval); activarea e liberă și nu se umple; mersul (linia dreaptă × 1,3, la 1,2 m/s) ține sub 6 minute.
- **Aglomerația** ajunge la regulă printr-un `CrowdSignal`, din două surse. Coada de la stand (`QueueReading`: `poi_id`, `waiting`, `wait_seconds`, `level`, `trend`, `status`), când e proaspătă, are întâietate: se anunță la `level == free` și `trend != rising`. Altfel contează încărcarea zonei: „Liber” și, din ultimele trei citiri, ultima nu peste prima. Fără niciuna, necunoscut, deci niciun anunț.
- **Cozile** vin de la `GET /v1/events/{event_id}/queues` (`getQueues`), prin `APIFestivalService.activationQueues()`, odată cu ocuparea. Lista le arată („4 la coadă · cam 3 min”). Un 404 sau orice altă eroare înseamnă „fără date despre cozi”: nu se arată nicio eroare, iar regula se întoarce la încărcarea zonei. Fără coadă, cele 19 activări de pe promenadă nu au aglomerație cunoscută și nu se anunță; se pot alege, iar lista le arată fără cifră.
- **Când se verifică:** la fiecare poziție și la fiecare citire a aglomerației, pe care motorul de localizare o cere la 10 secunde cu aplicația în față (30 în fundal), doar cât există alegeri.
- **Notificarea** trece prin `ActivationNotifier`, cu același acord separat. La apăsare se deschide Harta, cu activarea marcată; rândul ei apare sub hartă și fără permisiunea de notificări.
- Merge doar cu server și cu urmărirea pornită (`FeatureFlags.interestNudges`). Pentru capturi: `-FFTab map -FFInterests partener-essence`.
- Fiecare telefon așteaptă o întârziere proprie de 0–4 minute ale serii, scoasă din identificatorul lui și al activării, apoi verifică din nou. E doar o împrăștiere: coordonarea adevărată cere serverul și nu e construită.
- Cel mult un anunț pe activare pe seară și unul la 10 minute ale serii, liniște comună, în ambele sensuri, cu activările din apropiere.

### Activările din apropiere

Lângă o activare a unui partener, telefonul arată o notificare locală: „Red Bull e la 40 m de tine”. Hotărăște singur, din pozițiile pe care le are deja; serverul nu află nimic (`docs/07-panouri-web-design.md`, „Varianta de demo: notificarea pleacă de pe telefon”).

- **Regula** este `NearbyActivations`, în `LocationCore`: vizitator confirmat în incintă, poziție cu precizie de cel mult 50 m, cel mult 60 m până la activare. Fiecare activare se anunță o dată pe seară și cel mult una la 10 minute ale serii, pe ceasul evenimentului. O seară nouă sau repornită le ia de la capăt. Starea stă în `stare.json`, lângă vizite.
- **Activările** sunt cele 23 de puncte cu `category: activation` din `map/demo-map.geojson`, pus în aplicație la build. Serverul nu servește încă `GET /v1/events/{event_id}/pois`.
- **Acordul** se cere separat de localizare, din rândul „Activări lângă tine” de sub hartă, care apare doar cât nu a fost cerut niciodată. Fără el nu apare notificarea, dar activarea este marcată pe hartă la fel.
- **La apăsarea notificării** se deschide Harta, cu activarea marcată și cu numele și distanța ei sub hartă. Notificarea apare și cu aplicația deschisă.
- Regula se verifică la fiecare poziție primită. Un telefon care stă pe loc lângă a doua activare o află la următoarea poziție, în Simulator după cel mult 20 de secunde.
- Merge doar cu server și cu urmărirea pornită (`FeatureFlags.nearbyActivations`, `zoneTracking`). „FestFlow Demo” nu are motor de localizare, deci nici notificări.
- Din Simulator, cu telefonul deja în incintă: `xcrun simctl location <udid> set 43.9641761,28.6431255` îl pune lângă Red Bull.

### Datele demo

- **Programul** (`Resources/beach-please-2025.json`) este cel anunțat pentru Main Stage la Beach, Please! 2025, cu sursa în fișier. Sunt publice doar orele de început, deci un concert ține până la următorul moment din program. Id-urile sunt cele din contract (`asap-rocky`).
- **Harta** este fișierul comun `map/demo-map.geojson`, pus în aplicație la build. Din el se folosesc perimetrul și zonele; cu serviciul real vin de la `GET /v1/events/{event_id}/zones`.
- **Vizitele** din `SampleFestivalService.statistics()` sunt inventate. Cu serviciul real vin de la `GET /v1/devices/{device_id}/events/{event_id}/stats` (`getVisitorStats`), câte o seară: vizitele din zone una câte una (`visits`) și intervalul din perimetru (`stay`), calculate de server din evenimentele trimise de acest telefon. `APIFestivalService.statistics()` le pune în `VisitorStatistics`, cu totalurile serverului. Cât vizitatorul este încă înăuntru, șederea este deschisă (`Stay.isOngoing`) și povestea nu spune o oră de plecare. Un server mai vechi trimite doar totaluri: povestea rămâne atunci fără artiști, favoriți și noapte. Tot restul se calculează din ele și din program, în `FestivalRecap`: timpul pe zone, artiștii prinși (cel puțin 10 minute la scenă în timpul concertului), favoriții bifați, profilul. Ce rămâne din timpul în perimetru în afara zonelor apare ca „Promenadă și alei”, deci totalurile se adună. Cifrele nu se scriu de mână în ecrane.

### Ce urmează

- **Trimiterea printr-un `URLSession` de fundal**, pentru ce rămâne în coadă după ce aplicația e suspendată. Acum pleacă la următoarea deschidere sau trezire.

Proiectul folosește izolarea implicită pe `MainActor`. Închiderile chemate de sistem de pe alte fire, cum sunt culorile dinamice, trebuie scrise `nonisolated` sau `@Sendable`, altfel aplicația se oprește la rulare.
