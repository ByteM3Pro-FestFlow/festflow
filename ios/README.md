# Aplicația iOS FestFlow

SwiftUI, doar iPhone, iOS 17+. Cinci file: festivalurile, de unde se alege un festival și se cumpără biletul, biletul, programul cu artiștii favoriți, harta și „Festivalul tău”, statisticile vizitatorului spuse ca o poveste pe tot ecranul.

Toate comenzile de mai jos se rulează din directorul `ios/`.

## Pornire

Ai nevoie de Xcode 26 sau mai nou și de XcodeGen (`brew install xcodegen`).

```bash
xcodegen generate && open FestFlow.xcodeproj
```

`FestFlow.xcodeproj` și `FestFlow/Info.plist` se generează din `project.yml` și nu intră în Git. Rulează din nou `xcodegen generate` după ce adaugi, muți sau ștergi fișiere.

În Simulator camera nu poate scana, deci codul biletului se scrie de mână. Fără server merg codurile din catalog: `FF-DEMO-2026` pentru evenimentul demo, `FF-NEON-2027` și `FF-FOC-2027` pentru festivalurile inventate. Cu server, un bilet rămâne al primului telefon care îl înregistrează, deci fiecare telefon are codul lui: `FF-DEMO-2026` sau unul dintre `FF-DEMO-0001` … `FF-DEMO-0100`.

## Festivaluri și cumpărarea biletului

Fila „Festivaluri” arată catalogul. Vizitatorul deschide un festival, îi vede programul și biletele, îl alege ca să-și pună favoriții din fila „Program” și poate cumpăra un bilet. Toată partea aceasta stă în spatele lui `FeatureFlags.ticketShop`; cu el oprit, aplicația rămâne cu patru file și biletul se adaugă doar cu codul.

- **Plata este simulată.** Nu se cer date de card și nu se plătește nimic. Fără server, vizitatorul primește biletul demo al festivalului. Cu server, aplicația ia un bilet liber dintre `FF-DEMO-0001` … `FF-DEMO-0100` și îl leagă de telefon, exact ca la scanare; serverul nu vinde bilete.
- **Un bilet pe telefon.** Biletul cumpărat îl înlocuiește pe cel de dinainte.
- **Festivalul ales.** Programul și favoriții țin de festivalul de pe bilet sau, fără bilet, de cel ales din catalog. Favoriții se păstrează pe fiecare festival; cei aleși înainte de bilet rămân pe telefon și pleacă la server odată cu el.
- **Catalogul** este `Resources/festivals.json`: textul, ilustrația, biletele cu prețuri și codul demo ale fiecărui festival. Prețurile sunt inventate. Cu server, lista vine de la `GET /v1/events` (în demo, un singur eveniment), iar prezentarea și biletele tot din acest fișier, pentru că în contract nu există.
- **Un festival nou în datele demo:** un fișier de program în `Resources/`, în formatul lui `beach-please-2025.json`, o intrare în `festivals.json` și o copertă în `Assets.xcassets/Illustrations`. „Nopți de Neon” și „Foc de Tabără” sunt inventate cu totul, cu artiști care nu există.

## Schimbarea direcției vizuale

Ecranele nu își scriu propriile culori, colțuri, litere sau desene. O direcție nouă se pune în trei locuri, fără să atingi `Features/`:

| Unde | Ce ține |
| --- | --- |
| `FestFlow/Design/Theme.swift` | Culorile pe temă deschisă și închisă, colțurile (`Theme.Radius`), distanțele (`Theme.Space`), litera de afiș (`Theme.Poster`) și paletele poveștii |
| `FestFlow/Design/Motion.swift` | Mișcarea și vibrațiile: durate și arcuri (`Theme.Motion`), vibrațiile după sensul lor (`Theme.Haptic`), intrarea elementelor, starea apăsată, conținutul care se încarcă, tranzițiile |
| `FestFlow/Design/Components.swift` | Piesele comune: card, butoane, etichete, preț, stare goală, coperta de festival |
| `FestFlow/Assets.xcassets/Illustrations` | Desenele, ca SVG: copertele festivalurilor (`cover-…`, 800 × 500) și desenele stărilor goale (`spot-…`, 480 × 320, fundal transparent) |

Mișcarea urmează ghidurile Apple (Human Interface Guidelines): are un rost, e scurtă, nu ține omul în loc și nu e singurul fel în care se transmite ceva. Cu „Reducere mișcare” pornit, piesele din `Motion.swift` trec singure pe o estompare scurtă, deci ecranele nu verifică setarea. Un ecran nu scrie durate, arcuri sau vibrații proprii.

Un desen se înlocuiește punând alt SVG cu același nume. Numele desenelor de stare sunt în `Illustration` (`Components.swift`); ale copertelor, în `festivals.json`. Dacă un desen lipsește, în locul lui apare o suprafață colorată, deci aplicația merge și cu desenele pe jumătate schimbate. Desenele folosesc aceleași culori ca `StoryPalette`; verdele, galbenul și roșul rămân doar pentru încărcarea zonelor. Catalogul de imagini acceptă doar SVG simplu: forme, trasee și degradeuri, fără text, filtre, măști sau CSS.

## Adresa API-ului

Implicit `https://api.andreinita.com`, din `Config/Base.xcconfig`. Pentru un server local, copiază `Config/Local.xcconfig.example` ca `Config/Local.xcconfig` și păstrează doar ce schimbi; fișierul nu intră în Git. Tot acolo se pun altă echipă de semnare și alt bundle ID.

## Cu sau fără server

Aplicația ia datele de la API doar dacă are un token. Fără el merge cu datele demo din ea, deci se poate arăta și fără rețea.

Tokenul este `MCP_TOKEN` din `infra/.env` de pe server, același pentru tot demo-ul. Pune-l în `Config/Local.xcconfig`, pe linia `API_TOKEN = `, și construiește din nou. Ajunge în aplicația instalată, deci nu o dați altcuiva.

Cu server, la fiecare pornire aplicația confirmă telefonul și biletul și trimite favoriții. Așa ajung acolo și cele alese înainte, și cele pierdute dacă baza de date a fost refăcută. „Festivalul tău” rămâne gol până când serverul calculează statisticile vizitatorului (`getVisitorStats` din contract).

## Clientul API

Codul din `Packages/APIClient/Sources/APIClient/Generated` se generează din `contracts/openapi.yaml` și nu se editează. După o schimbare de contract:

```bash
scripts/generate-api.sh
```

Cu `--check`, scriptul spune doar dacă este la zi. Prima rulare descarcă generatorul și durează câteva minute; cine doar construiește aplicația nu are nevoie de el.

## Teste

```bash
for p in LocationCore SyncQueue APIClient; do swift test --package-path Packages/$p || break; done
```

```bash
xcodebuild test -project FestFlow.xcodeproj -scheme FestFlow -destination 'platform=iOS Simulator,name=iPhone 17 Pro'
```

## Instalarea pe un iPhone

1. Leagă telefonul cu cablu și apasă „Trust” / „Ai încredere” pe el.
2. Pe telefon: Setări, Intimitate și securitate, Mod Dezvoltator, pornit. Telefonul repornește. Opțiunea apare abia după ce telefonul a fost legat la un Mac cu Xcode.
3. În Xcode: Settings, Accounts, contul Apple al echipei din `Config/Base.xcconfig`. Pentru alt cont, pune `DEVELOPMENT_TEAM` și `APP_BUNDLE_ID` în `Config/Local.xcconfig` și rulează `xcodegen generate`.
4. Alege telefonul ca destinație și apasă Run. Cu un cont Apple gratuit, la prima pornire mergi pe telefon la Setări, General, VPN și gestionare dispozitiv și aprobă dezvoltatorul; aplicația expiră după 7 zile.
5. În aplicație: Harta, „Vezi unde ești pe hartă”, Continuă, apoi în cererea iOS „Permiteți în timpul utilizării aplicației”, cu „Localizare precisă: Da”. Pasul al doilea: „Permite „Întotdeauna””, apoi „Schimbați la permisiune permanentă”. „Permiteți o dată” nu ajunge. Cererea pentru „Întotdeauna” apare o singură dată; dacă ai refuzat-o, schimbi din Setări, Aplicații, FestFlow, Localizare.

## Cum e împărțit codul

| Unde | Ce ține |
| --- | --- |
| `Packages/LocationCore` | Puncte, poligoane, în ce zonă cade o citire. Swift pur, fără iOS. |
| `Packages/SyncQueue` | Evenimentul care așteaptă trimiterea și protocolul cozii, cu o variantă în memorie. |
| `Packages/APIClient` | Adresa API-ului și, după ce `contracts/` ajunge în `main`, clientul generat. |
| `FestFlow/Services` | `FestivalService`, protocolul din spatele ecranelor, `SampleFestivalService`, cu datele demo, `APIFestivalService`, peste clientul generat, și `FestivalCatalog`, catalogul din aplicație. |
| `FestFlow/Features` | Ecranele: `Discover` (catalogul și pagina unui festival), `Purchase`, `Ticket`, `LineUp`, `VenueMap`, `Recap`. |
| `FestFlow/App/DebugLaunch.swift` | Argumente de pornire pentru capturi în Simulator, doar în varianta de dezvoltare: deschid o filă, pun un bilet, aleg un festival. Lista lor e în fișier. |
| `FestFlow/Location` | Permisiunea de localizare, în doi pași. |
| `FestFlow/Design` | Direcția vizuală: `Theme.swift` și `Components.swift`. Nicio culoare nu se scrie în altă parte. Vezi „Schimbarea direcției vizuale”. |

### Datele demo

- **Programul** (`Resources/beach-please-2025.json`) este cel anunțat pentru Main Stage la Beach, Please! 2025, cu sursa în fișier. Sunt publice doar orele de început, deci un concert ține până la următorul moment din program. Id-urile sunt cele din contract (`asap-rocky`).
- **Harta** este fișierul comun `map/demo-map.geojson`, pus în aplicație la build. Din el se folosesc perimetrul și zonele; cu serviciul real vin de la `GET /v1/events/{event_id}/zones`.
- **Vizitele** din `SampleFestivalService.statistics()` sunt inventate. Tot restul se calculează din ele și din program, în `FestivalRecap`: timpul pe zone, artiștii prinși (cel puțin 10 minute la scenă în timpul concertului), favoriții bifați, profilul. Ce rămâne din timpul în perimetru în afara zonelor apare ca „Promenadă și alei”, deci totalurile se adună. Cifrele nu se scriu de mână în ecrane.

### Ce urmează

- **Datele reale:** un nou tip care respectă `FestivalService`, peste clientul generat, pus în `FestFlowApp` în locul lui `SampleFestivalService`. Ecranele nu se schimbă; eticheta „Date demo” urmează `isSampleData`. Contractul dă timpul pe zone, nu și vizitele una câte una: artiștii prinși se calculează din vizitele păstrate pe telefon (taskul 13).
- **Localizarea (taskul 13):** vizitele și coada pe disc pornesc din `ZoneMap` și `EventStore`. Când trimite evenimente reale, `FeatureFlags.zoneTracking` devine `true` și dispare textul care spune că aplicația nu înregistrează nimic. Textele de permisiune descriu deja comportamentul complet.

Proiectul folosește izolarea implicită pe `MainActor`. Închiderile chemate de sistem de pe alte fire, cum sunt culorile dinamice, trebuie scrise `nonisolated` sau `@Sendable`, altfel aplicația se oprește la rulare.
