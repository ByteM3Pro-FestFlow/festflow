# Aplicația iOS FestFlow

SwiftUI, doar iPhone, iOS 17+. Patru ecrane: biletul, programul cu artiștii favoriți, harta și „Festivalul tău”, statisticile vizitatorului spuse ca o poveste pe tot ecranul.

Toate comenzile de mai jos se rulează din directorul `ios/`.

## Pornire

Ai nevoie de Xcode 26 sau mai nou și de XcodeGen (`brew install xcodegen`).

```bash
xcodegen generate && open FestFlow.xcodeproj
```

`FestFlow.xcodeproj` și `FestFlow/Info.plist` se generează din `project.yml` și nu intră în Git. Rulează din nou `xcodegen generate` după ce adaugi, muți sau ștergi fișiere.

În Simulator camera nu poate scana, deci codul biletului se scrie de mână. Fără server merge doar `FF-DEMO-2026`. Cu server, un bilet rămâne al primului telefon care îl înregistrează, deci fiecare telefon are codul lui: `FF-DEMO-2026` sau unul dintre `FF-DEMO-0001` … `FF-DEMO-0100`.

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
| `FestFlow/Services` | `FestivalService`, protocolul din spatele ecranelor, și `SampleFestivalService`, cu datele demo. |
| `FestFlow/Features` | Cele patru ecrane. |
| `FestFlow/Location` | Permisiunea de localizare, în doi pași. |
| `FestFlow/Design/Theme.swift` | Rolul fiecărei culori, literele și paletele poveștii. Valorile vin din `design/`, comune cu panoul. Nicio culoare nu se scrie în altă parte. |

### Datele demo

- **Programul** (`Resources/beach-please-2025.json`) este cel anunțat pentru Main Stage la Beach, Please! 2025, cu sursa în fișier. Sunt publice doar orele de început, deci un concert ține până la următorul moment din program. Id-urile sunt cele din contract (`asap-rocky`).
- **Harta** este fișierul comun `map/demo-map.geojson`, pus în aplicație la build. Se desenează la fel ca în panou, fără MapKit. Perimetrul și zonele vin, cu serviciul real, de la `GET /v1/events/{event_id}/zones`; aleile, intrările și punctele de interes, din fișier. Cât de pline sunt zonele se vede deocamdată doar cu datele demo: pentru server mai trebuie adăugată operația `getOccupancy` în clientul generat și `venueActivity()` în `APIFestivalService`.
- **Vizitele** din `SampleFestivalService.statistics()` sunt inventate. Tot restul se calculează din ele și din program, în `FestivalRecap`: timpul pe zone, artiștii prinși (cel puțin 10 minute la scenă în timpul concertului), favoriții bifați, profilul. Ce rămâne din timpul în perimetru în afara zonelor apare ca „Promenadă și alei”, deci totalurile se adună. Cifrele nu se scriu de mână în ecrane.

### Ce urmează

- **Datele reale:** un nou tip care respectă `FestivalService`, peste clientul generat, pus în `FestFlowApp` în locul lui `SampleFestivalService`. Ecranele nu se schimbă; eticheta „Date simulate” urmează `isSampleData`. Contractul dă timpul pe zone, nu și vizitele una câte una: artiștii prinși se calculează din vizitele păstrate pe telefon (taskul 13).
- **Localizarea (taskul 13):** vizitele și coada pe disc pornesc din `ZoneMap` și `EventStore`. Când trimite evenimente reale, `FeatureFlags.zoneTracking` devine `true` și dispare textul care spune că aplicația nu înregistrează nimic. Textele de permisiune descriu deja comportamentul complet.

Proiectul folosește izolarea implicită pe `MainActor`. Închiderile chemate de sistem de pe alte fire, cum sunt culorile dinamice, trebuie scrise `nonisolated` sau `@Sendable`, altfel aplicația se oprește la rulare.
