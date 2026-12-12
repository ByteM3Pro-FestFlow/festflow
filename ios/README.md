# Aplicația iOS FestFlow

SwiftUI, doar iPhone, iOS 17+. Patru ecrane: biletul, programul cu artiștii favoriți, harta și „Festivalul tău”, statisticile vizitatorului spuse ca o poveste pe tot ecranul.

Toate comenzile de mai jos se rulează din directorul `ios/`.

## Pornire

Ai nevoie de Xcode 26 sau mai nou și de XcodeGen (`brew install xcodegen`).

```bash
xcodegen generate && open FestFlow.xcodeproj
```

`FestFlow.xcodeproj` și fișierele `Info.plist` se generează din `project.yml` și nu intră în Git. Rulează din nou `xcodegen generate` după ce adaugi, muți sau ștergi fișiere.

În Simulator camera nu poate scana, deci codul biletului se scrie de mână. Fără server merge doar `FF-DEMO-2026`. Cu server, un bilet rămâne al primului telefon care îl înregistrează, deci fiecare telefon are codul lui: `FF-DEMO-2026` sau unul dintre `FF-DEMO-0001` … `FF-DEMO-0100`.

## Adresa API-ului

Implicit `https://api.andreinita.com`, din `Config/Base.xcconfig`. Pentru un server local, copiază `Config/Local.xcconfig.example` ca `Config/Local.xcconfig` și păstrează doar ce schimbi; fișierul nu intră în Git. Tot acolo se pun altă echipă de semnare și alt bundle ID.

## Cu sau fără server

Aplicația ia datele de la API doar dacă are un token. Fără el merge cu datele demo din ea, deci se poate arăta și fără rețea.

Tokenul este `MCP_TOKEN` din `infra/.env` de pe server, același pentru tot demo-ul. Pune-l în `Config/Local.xcconfig`, pe linia `API_TOKEN = `, și construiește din nou. Ajunge în aplicația instalată, deci nu o dați altcuiva.

Cu server, la fiecare pornire aplicația confirmă telefonul și biletul și trimite favoriții. Așa ajung acolo și cele alese înainte, și cele pierdute dacă baza de date a fost refăcută. „Festivalul tău” rămâne gol până când serverul calculează statisticile vizitatorului (`getVisitorStats` din contract).

## Aplicația demo, de arătat oamenilor

Schema `FestFlowDemo` construiește „FestFlow Demo”: aceleași ecrane, dar pline de la prima pornire. Are biletul înregistrat, șase favoriți aleși, harta și povestea completă. Nu cere server, token, scanare sau localizare.

- **Pornire:** în Xcode alege schema `FestFlowDemo` și apasă Run, în Simulator sau pe telefon. Pașii pentru telefon sunt cei de la „Instalarea pe un iPhone”, fără ultimul.
- **Stă lângă aplicația obișnuită:** are alt bundle ID (`$(APP_BUNDLE_ID).demo`) și alt nume.
- **Între două persoane:** închide aplicația din comutatorul de aplicații și deschide-o din nou. Biletul și favoriții revin la starea de început; permisiunea de localizare, dacă a fost dată, rămâne.
- **Folosește mereu datele din ea**, chiar dacă `API_TOKEN` e pus în `Config/Local.xcconfig`. Nici adresa, nici tokenul nu ajung în aplicație.
- **Fără internet** merge tot, și harta: se desenează din fișierul pus în aplicație.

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
xcodebuild test -project FestFlow.xcodeproj -scheme FestFlow -destination 'platform=iOS Simulator,name=iPhone 17 Pro'
```

```bash
xcodebuild test -project FestFlow.xcodeproj -scheme FestFlowDemo -destination 'platform=iOS Simulator,name=iPhone 17 Pro'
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
- Ctrl+C redă telefonului locația adevărată. Dacă puntea a fost oprită forțat: `xcrun devicectl device simulate location clear --device <udid>`.

Telefonul devine marionetă, deci apare în date ca simulat. Verificată cap-coadă în Simulator; pe un iPhone fizic încă nu.

## Cum e împărțit codul

| Unde | Ce ține |
| --- | --- |
| `Packages/LocationCore` | Puncte, poligoane, în ce zonă cade o citire. Swift pur, fără iOS. |
| `Packages/SyncQueue` | Evenimentul care așteaptă trimiterea și protocolul cozii, cu o variantă în memorie. |
| `Packages/APIClient` | Adresa API-ului și, după ce `contracts/` ajunge în `main`, clientul generat. |
| `FestFlow/Services` | `FestivalService`, protocolul din spatele ecranelor, și `SampleFestivalService`, cu datele demo. |
| `FestFlow/Features` | Cele patru ecrane. |
| `FestFlow/Location` | Permisiunea de localizare, în doi pași, motorul de localizare și notificarea despre activările din apropiere. |
| `FestFlow/Design/Theme.swift` | Rolul fiecărei culori, literele și paletele poveștii. Valorile vin din `design/`, comune cu panoul. Nicio culoare nu se scrie în altă parte. |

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
- **Harta** este fișierul comun `map/demo-map.geojson`, pus în aplicație la build. Se desenează la fel ca în panou, fără MapKit. Perimetrul și zonele vin, cu serviciul real, de la `GET /v1/events/{event_id}/zones`; aleile, intrările și punctele de interes, din fișier. Arată ce e unde și unde se intră cu bilet. Cât de aglomerat e nu apare pe ea: asta se vede doar în panou.
- **Vizitele** din `SampleFestivalService.statistics()` sunt inventate. Tot restul se calculează din ele și din program, în `FestivalRecap`: timpul pe zone, artiștii prinși (cel puțin 10 minute la scenă în timpul concertului), favoriții bifați, profilul. Ce rămâne din timpul în perimetru în afara zonelor apare ca „Promenadă și alei”, deci totalurile se adună. Cifrele nu se scriu de mână în ecrane.

### Ce urmează

- **Artiștii prinși, cu date reale:** contractul dă timpul pe zone, nu și vizitele una câte una. Se pot calcula din vizitele văzute de `VisitTracker` pe telefon, dacă se păstrează și după trimitere.
- **Trimiterea printr-un `URLSession` de fundal**, pentru ce rămâne în coadă după ce aplicația e suspendată. Acum pleacă la următoarea deschidere sau trezire.

Proiectul folosește izolarea implicită pe `MainActor`. Închiderile chemate de sistem de pe alte fire, cum sunt culorile dinamice, trebuie scrise `nonisolated` sau `@Sendable`, altfel aplicația se oprește la rulare.
