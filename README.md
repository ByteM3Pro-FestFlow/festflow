<div align="center">

# FestFlow

**Agentul AI de operațiuni pentru festivaluri, supravegheat de om.**

FestFlow transformă locația telefoanelor și trecerile de la porți în cifre operaționale,<br>
vede problemele cu 15–30 de minute înainte și propune ce e de făcut. Omul hotărăște dintr-o apăsare.

[Demo live](https://festflow.andreinita.com) · [Prezentarea (PDF)](docs/prezentare/FestFlow-prezentare.pdf) · [Documentație](#documentație) · [Pornire rapidă](#pornire-rapidă)

`SwiftUI` · `FastAPI` · `PostgreSQL + PostGIS` · `Redis` · `Next.js` · `MCP` · `Claude`

<br>

<img src="docs/prezentare/img/agent-flux.png" alt="Secțiunea Agent din panou: cardul porții Acces rapid Est, fluxul de decizii cu Acceptă, Respinge și Anulează și regulile permanente" width="100%">

</div>

> [!NOTE]
> FestFlow este un demo de hackathon, construit de echipa **ByteM3 Pro** pentru echipa Nibiru. **Toate datele sunt simulate**: biletele, vizitatorii și mișcarea lor, pe o hartă demo după modelul Nibiru. Fiecare ecran cu cifre poartă eticheta „Date simulate”.

## Cuprins

- [De ce](#de-ce)
- [Cum funcționează](#cum-funcționează)
- [Agentul de operațiuni](#agentul-de-operațiuni)
- [Panourile web](#panourile-web)
- [Aplicația de iPhone](#aplicația-de-iphone)
- [Din propriul Claude, prin MCP](#din-propriul-claude-prin-mcp)
- [Confidențialitate](#confidențialitate)
- [Structura repo-ului](#structura-repo-ului)
- [Pornire rapidă](#pornire-rapidă)
- [Starea proiectului](#starea-proiectului)
- [Documentație](#documentație)
- [Echipa și licența](#echipa-și-licența)

## De ce

Aglomerația costă bani, iar organizatorul o vede abia după ce s-a format.

| Problema | Ce se întâmplă azi |
| --- | --- |
| **Clienți pierduți la coadă** | Un bar vede câți a servit, nu câți au plecat de la coadă fără să cumpere. |
| **Oameni plătiți în locul greșit** | Personalul se mută după ce coada s-a format. Până atunci, unii stau la porți goale, iar alte porți se blochează. |
| **Soluții scumpe și grele legal** | Hardware în fiecare colț și urmărirea fiecărui om costă mult și cer acorduri pentru fiecare vizitator. |

FestFlow răspunde în trei pași: **colectează** ieftin (o aplicație pe telefoanele pe care oamenii le au deja, plus un senzor fără camere la fiecare intrare), **analizează** cu un agent AI care citește cifrele serii și **lasă decizia omului**, care acceptă, respinge sau anulează.

## Cum funcționează

```mermaid
flowchart LR
    subgraph Colectare
        APP["Aplicația de iPhone<br/>GPS și geofencing"]
        SENZOR["Senzorul de la poartă<br/>Raspberry Pi cu radar"]
        SIM["Simulatorul<br/>telefoane și senzori virtuali"]
    end

    API["Backend<br/>FastAPI · PostgreSQL cu PostGIS · Redis"]
    AGENT["Agentul de operațiuni<br/>Claude, cu limitele în cod"]
    PANOU["Panourile web<br/>Next.js"]
    MCP["Serverul MCP<br/>14 unelte de citire"]

    APP -->|"intrări și ieșiri din zone, ETA"| API
    SENZOR -->|"treceri, cu sensul lor"| API
    SIM -->|"evenimente și tabloul operațional"| API
    API -->|"cifre și probleme detectate"| AGENT
    AGENT -->|"decizii, doar prin unelte"| API
    API -->|"flux live"| PANOU
    PANOU -->|"Acceptă · Respinge · Anulează"| API
    API --> MCP
    API -->|"comenzi"| SIM
```

- **Aplicația spune unde merg oamenii, pe un eșantion.** Datele vin doar de la cei care au aplicația și au acceptat localizarea.
- **Senzorul spune câți au intrat.** Raportul dintre cele două extrapolează eșantionul la tot publicul.
- **Codul calculează, modelul alege.** Toate cifrele și problemele detectate vin din cod determinist din backend. Modelul alege dintre acțiunile permise și explică.
- **Simulatorul este lumea agentului.** O seară cu 6.000 de oameni simulați, 177 de puncte de interes și 152 de senzori virtuali de coadă: mulțimea de pe hartă reacționează la decizii.

## Agentul de operațiuni

Agentul vede ce ar vedea un organizator real, niciodată adevărul din simulator. Hotărăște unde lipsesc angajați, ce poartă va fi depășită, ce bar are coadă și unde e nevoie de oameni la un incident.

| Pas | Cine | Ce face |
| --- | --- | --- |
| **1. Declanșator** | Cod | O zonă aproape plină, o coadă peste prag, lipsă de angajați la o poartă, un incident, un vârf din prognoză. |
| **2. Context** | Cod | Doar agregate, construite din aceleași servicii ca panourile. Fiecare cifră își poartă ora. Niciun grup sub 10 persoane. |
| **3. Acțiune** | Model | Alege dintre acțiunile permise, doar prin unelte. Limitele din cod răspund: permisă, cere accept sau refuzată. |
| **4. Rezultat** | Cod | Decizia își arată cifrele de dinainte și de după, pe același card, după zece minute ale serii. |

Autonomia are două trepte:

- **Se execută singur:** mutările interne care se pot anula, adică angajați între posturi, culoare la porți, oameni la un stand.
- **Cere o apăsare a omului:** tot ce ajunge la vizitatori, orice închidere și orice incident medical sau de securitate.

Dacă modelul nu răspunde, agentul intră vizibil în pauză, iar dispecerul după reguli din simulator lucrează mai departe.

<p align="center">
  <img src="docs/prezentare/img/agent-chat.png" alt="Chatul Întreabă agentul, deschis lângă fluxul de decizii" width="49%">
  <img src="docs/prezentare/img/agent-harta.png" alt="Harta incintei, deschisă dintr-o decizie, cu angajații trimiși de agent la Acces rapid Est" width="49%">
</p>

<p align="center"><sub><b>Stânga:</b> organizatorul întreabă „de ce?”, iar răspunsul vine cu cifrele deciziei. <b>Dreapta:</b> din orice decizie se ajunge pe hartă, la locul ei.</sub></p>

## Panourile web

O aplicație Next.js cu două roluri, alese la intrare: **adminul** supraveghează agentul și vede unde lipsește personal, iar **angajatul** răspunde dacă poate merge unde e nevoie.

<p align="center">
  <img src="docs/readme/panou-acum.png" alt="Vederea Acum: cifrele serii, harta incintei cu zonele colorate după încărcare și lista zonelor unde e nevoie de oameni" width="100%">
</p>

<p align="center"><sub><b>Acum.</b> Câți sunt în incintă, câți sosesc, harta colorată după încărcare și zonele unde e nevoie de oameni în ora următoare.</sub></p>

<p align="center">
  <img src="docs/readme/panou-seara.png" alt="Vederea Seara: curba publicului cu bilet, măsurată, corectată cu ETA și prezisă din preferințe, și prognoza pe artist" width="49%">
  <img src="docs/readme/panou-zone.png" alt="Vederea Zone: tabelul zonelor cu oameni, încărcare, tendință, timp mediu și angajați" width="49%">
</p>

<p align="center"><sub><b>Seara.</b> Publicul măsurat, corectat cu ETA și prezis din preferințe, plus prognoza pe fiecare artist. <b>Zone.</b> Încărcarea, tendința și personalul fiecărei zone.</sub></p>

<p align="center">
  <img src="docs/prezentare/img/live.jpg" alt="Vederea Urmărire: harta live cu telefoanele echipei trase pe hartă și starea fiecăruia" width="49%">
  <img src="docs/prezentare/img/drum.jpg" alt="Vederea Drum: inelele de distanță din jurul incintei, cu publicul aflat pe drum" width="49%">
</p>

<p align="center"><sub><b>Urmărire.</b> Harta live din API, cu iPhone-urile echipei mutate direct pe hartă. <b>Drum.</b> Câți vizitatori cu bilet sunt la 5, 4, 3, 2 și 1 km de intrare: coada se vede înainte să se formeze.</sub></p>

<p align="center">
  <img src="docs/readme/business.jpg" alt="Pagina Business: opriri la standuri, clienți pierduți la cozi și timpul petrecut de public în fiecare zonă" width="100%">
</p>

<p align="center"><sub><b>Business.</b> Cine vinde și cine pierde clienți la coadă, pe locație, pe brand sau pe zonă, cu descărcare în CSV.</sub></p>

## Aplicația de iPhone

SwiftUI nativ, iOS 17+. Biletul este motivul pentru care vizitatorul instalează aplicația; din clipa aceea, fiecare pas al lui devine o cifră pentru organizator, agregată, nu despre el.

<p align="center">
  <img src="docs/readme/ios-bilet.png" alt="Cinci ecrane: catalogul de festivaluri, pagina festivalului, cumpărarea biletului, biletul cu cod QR și programul cu artiștii favoriți" width="100%">
</p>

<p align="center"><sub><b>De la bilet la program.</b> Festivalurile, pagina festivalului, cumpărarea (plată simulată), biletul cu cod QR și programul cu favoriți, din care iese prognoza pe artist.</sub></p>

<p align="center">
  <img src="docs/readme/ios-harta.png" alt="Patru ecrane ale hărții: zonele incintei, filtrul de activări, o zonă aleasă și lista de locuri" width="80%">
</p>

<p align="center"><sub><b>În incintă.</b> Harta cu zonele cu bilet și promenada, filtrele pe categorii, timpul petrecut într-o zonă și căutarea printre cele 177 de locuri.</sub></p>

<p align="center">
  <img src="docs/readme/ios-poveste.png" alt="Cinci ecrane din Festivalul tău: rezumatul, timpul petrecut, artistul preferat, timpul pe zone și afișul de trimis" width="100%">
</p>

<p align="center"><sub><b>După festival.</b> „Festivalul tău” spune seara ca o poveste pe tot ecranul, din aceleași vizite din care ies cifrele organizatorului. Vizitatorul nu primește recompense: beneficiul lui rămâne în aplicație.</sub></p>

Localizarea folosește doar GPS și geofencing, cu zone de cel puțin 30–40 m lățime. Aplicația rămâne utilizabilă fără localizare și are o coadă offline pentru evenimentele netrimise.

## Din propriul Claude, prin MCP

Echipa organizatorului poate întreba din propriul Claude tot ce se vede în panouri. Serverul MCP este la `https://api.andreinita.com/mcp` și are 14 unelte de citire, peste aceleași servicii ca panourile, deci cu aceleași cifre:

| Despre | Unelte |
| --- | --- |
| Public | `get_live_occupancy`, `get_dwell_stats`, `get_visitor_split`, `get_pois` |
| Prognoză | `get_arrival_forecast`, `get_artist_forecast` |
| Operațiuni | `get_operations`, `get_gate_staffing`, `get_situation`, `get_data_quality` |
| Agent | `list_decisions`, `get_decision`, `get_agent_state`, `list_policies` |

Schemele lor sunt în [`contracts/mcp/tools.json`](contracts/mcp/tools.json), iar regulile în [`docs/13-mcp.md`](docs/13-mcp.md).

## Confidențialitate

Cifre despre public, niciodată despre o persoană.

- **Doar agregate.** Panourile, MCP și agentul văd numai totaluri. Un grup sub 10 telefoane este ascuns și nu poate fi aflat prin scădere din alte cifre.
- **Acorduri separate.** Localizarea și notificările se cer fiecare cu explicația ei. Aplicația merge la fel și fără ele.
- **Senzor fără camere.** Radarul vede puncte care se mișcă, nu fețe. La API ajung doar numere de treceri.
- **Alegerile rămân pe telefon.** Activările bifate și notificările primite nu ajung la server. Zona de apropiere se potrivește pe dispozitiv; pleacă doar identificatorul ei, fără coordonate.

Detaliile sunt în [`docs/10-gdpr-app-store.md`](docs/10-gdpr-app-store.md).

## Structura repo-ului

| Director | Ce conține | Tehnologii |
| --- | --- | --- |
| [`ios/`](ios/README.md) | Aplicația pentru vizitatori | Swift, SwiftUI, XcodeGen |
| [`backend/`](backend/) | API, ingestie, cifre, agentul, serverul MCP | Python, FastAPI, SQLAlchemy, Alembic |
| [`web/`](web/README.md) | Panourile de admin și de angajat | Next.js, TypeScript, Tailwind CSS, MapLibre GL |
| [`simulator/`](simulator/README.md) | Seara simulată și camera ei de control | Python, uv |
| [`sensors/`](sensors/README.md) | Senzorul de la poartă și aplicația lui | Raspberry Pi, radar HLK-LD2450, Python |
| [`contracts/`](contracts/README.md) | API-ul, formatul evenimentelor și uneltele MCP | OpenAPI, JSON Schema |
| [`map/`](map/README.md) | Harta demo comună, citită de toate componentele | GeoJSON |
| [`design/`](design/README.md) | Tema unică: culori, raze, litere | Design tokens |
| [`infra/`](infra/README.md) | Docker Compose, tunelul, rezerva locală | Docker, Cloudflare Tunnel |
| [`docs/`](docs/) | Documentația produsului și prezentarea | Markdown |

Contractul vine întâi: clienții Swift și TypeScript se generează din `contracts/`, nu se scriu de mână.

## Pornire rapidă

### Tot demo-ul, pe laptop

Ai nevoie de Docker Desktop pornit. Scriptul construiește și pornește panoul, API-ul, simulatorul, PostgreSQL și Redis și își creează singur `infra/.env`.

```bash
infra/local.sh porneste
```

```bash
infra/local.sh stare
```

```bash
infra/local.sh opreste
```

Panoul este apoi la `http://localhost:3000`. Detaliile sunt în [`infra/README.md`](infra/README.md), secțiunea „Rezerva locală”.

### Doar panoul, fără server

Fără API, panoul rulează pe o simulare din browser. Din `web/`:

```bash
npm install
```

```bash
AGENT_UI=1 npm run dev
```

### Aplicația de iPhone

Ai nevoie de Xcode 26 sau mai nou și de XcodeGen. Din `ios/`:

```bash
xcodegen generate && open FestFlow.xcodeproj
```

Schema `FestFlowDemo` pornește aplicația plină de la prima rulare, fără server, token sau localizare.

### Simulatorul

Din `simulator/`, cu [uv](https://docs.astral.sh/uv/):

```bash
uv sync
```

```bash
uv run festflow-sim run
```

Camera de control este apoi la `http://127.0.0.1:8765`.

### Adrese

| Ce | Public | Local |
| --- | --- | --- |
| Panouri web | `https://festflow.andreinita.com` | `http://127.0.0.1:3000` |
| API și ingestie | `https://api.andreinita.com` | `http://127.0.0.1:8000` |
| MCP | `https://api.andreinita.com/mcp` | `http://127.0.0.1:8000/mcp` |
| Camera de control a simulatorului | Nu, niciodată | `http://127.0.0.1:8765` |

## Starea proiectului

Construit la hackathonul început pe 12 decembrie 2026. În `main`:

- **Agentul:** bucla pe API-ul Claude, limitele din cod, deciziile cu Acceptă, Respinge și Anulează, regulile permanente și chatul.
- **Supravegherea:** secțiunea „Agent” pe date reale, legătura de la decizie la hartă, turul „Demo” și un test de fum în browser.
- **Simulatorul:** seara agentului, tabloul operațional, comenzile agentului aplicate pe hartă și scorul serii.
- **Datele:** aplicația de iPhone, ingestia, cifrele și prognoza, 14 unelte MCP, zonele de apropiere pe hartă, numărarea cu radarul la poartă.

În lucru:

- Scorul unei seri întregi cu agentul, față de aceeași seară fără el.
- Zonele de apropiere, încercate pe teren cu GPS real.
- Senzorul real, legat la panou.

Planul complet și ce nu a fost încă măsurat sunt în [`docs/01-semifinala.md`](docs/01-semifinala.md).

## Documentație

| Fișier | Despre |
| --- | --- |
| [`docs/00-rezumat-decizii.md`](docs/00-rezumat-decizii.md) | Contextul complet și toate deciziile, cu implicațiile lor |
| [`docs/01-semifinala.md`](docs/01-semifinala.md) | Planul de hackathon, starea și taskurile |
| [`docs/02-indicatori-si-prognoza.md`](docs/02-indicatori-si-prognoza.md) | Ocupare, sosiri, timp petrecut, scalare, prognoza pe artist |
| [`docs/03-arhitectura-infrastructura.md`](docs/03-arhitectura-infrastructura.md) | Stack-ul, Docker, serverul, tunelul |
| [`docs/04-aplicatia-ios.md`](docs/04-aplicatia-ios.md) | Ecranele aplicației de iPhone |
| [`docs/05-localizare-geofencing.md`](docs/05-localizare-geofencing.md) | Localizare, zone, ETA, coada offline |
| [`docs/06-backend.md`](docs/06-backend.md) | Modelul de date, endpoint-uri, procesare |
| [`docs/07-panouri-web-design.md`](docs/07-panouri-web-design.md) | Pagina de supraveghere, panourile și direcția vizuală |
| [`docs/08-senzori-hardware.md`](docs/08-senzori-hardware.md) | Senzorii de la intrări |
| [`docs/09-simulator-harta-demo.md`](docs/09-simulator-harta-demo.md) | Simulatorul, harta demo și desfășurarea demo-ului |
| [`docs/10-gdpr-app-store.md`](docs/10-gdpr-app-store.md) | Date personale, acorduri, texte de permisiune |
| [`docs/11-etape-livrare.md`](docs/11-etape-livrare.md) | Fazele de după semifinală |
| [`docs/12-agenti-ci.md`](docs/12-agenti-ci.md) | Bucla de agenți, CI și coada de merge |
| [`docs/13-mcp.md`](docs/13-mcp.md) | Agentul de operațiuni și serverul MCP |
| [`docs/14-statistici-predictii.md`](docs/14-statistici-predictii.md) | Statistici și predicții |
| [`docs/15-riscuri-surse.md`](docs/15-riscuri-surse.md) | Riscuri, întrebări deschise și surse |

Regulile de lucru din repo (ramuri, contracte, date) sunt în [`CLAUDE.md`](CLAUDE.md).

## Echipa și licența

Construit de echipa **ByteM3 Pro**.

Codul este proprietar, cu toate drepturile rezervate: vezi [`LICENSE`](LICENSE).
