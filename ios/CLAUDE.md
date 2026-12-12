# ios/ — aplicația pentru festivalieri

Citește: `docs/04-aplicatia-ios.md` (ecrane), `docs/05-localizare-geofencing.md` (localizare, zone, ETA, coada offline). Pentru texte de permisiune și date personale: `docs/10-gdpr-app-store.md`. Culori și tipografie: `docs/07-panouri-web-design.md`, secțiunea „Direcția vizuală”.

- Swift, SwiftUI, iPhone, iOS 17+. Logica stă în pachete Swift separate (`LocationCore`, `SyncQueue`, `APIClient`), fără dependențe de interfață.
- `LocationCore` este Swift pur, fără iOS: îl va folosi și simulatorul pe Linux.
- Proiectul se generează cu XcodeGen sau Tuist; nu edita `.xcodeproj`.
- Adresa API-ului: `https://api.andreinita.com`, pusă în configurarea proiectului, nu direct în cod.
- Clientul API se generează din `contracts/` cu `swift-openapi-generator`; nu îl scrie de mână.
- Aplicația rămâne utilizabilă fără localizare. Nu depinde de senzori.
- Localizarea, coada offline și localizarea în fundal sunt taskuri complexe (Fable).
