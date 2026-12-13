# FestFlow

**Un agent AI de operațiuni pentru festivaluri, supravegheat de om.** Telefoanele vizitatorilor și un senzor la fiecare intrare spun unde este publicul și încotro merge; agentul vede problemele cu 15–30 de minute înainte și propune ce e de făcut; organizatorul acceptă, respinge sau anulează dintr-o apăsare.

Proiectul echipei **ByteM3 Pro** la HackStage (12–13 decembrie 2026), construit ca demo pentru festivalul Nibiru. Toate datele din demo sunt **simulate**: bilete, vizitatori și mișcare, pe o hartă după modelul Nibiru.

> **In English, in short.** FestFlow turns visitors' phone locations (opt-in iOS app, geofencing only) and a radar sensor at each gate into aggregate, real-time crowd numbers for a festival. A Claude-based operations agent reads those numbers, spots problems 15–30 minutes ahead (a gate about to jam, a bar losing customers to its queue, missing staff) and proposes actions through tools, within limits enforced in code; a human accepts, rejects or undoes each one. The organiser can also ask the same questions from their own Claude through an MCP server with 14 read tools. Everything in the demo is simulated: 6,000 virtual visitors on a map modelled on the Nibiru festival. Documentation is in Romanian; [`llms.txt`](llms.txt) is the index for AI readers.

## Unde se vede

| Ce | Unde |
| --- | --- |
| Panoul live (staff și admin, fără parolă, date simulate) | https://festflow.andreinita.com |
| Starea API-ului | https://api.andreinita.com/health |
| Serverul MCP (cere token) | `https://api.andreinita.com/mcp` |
| Prezentarea, 17 pagini | [`docs/prezentare/FestFlow-prezentare.pdf`](docs/prezentare/FestFlow-prezentare.pdf) |
| Capturi din aplicația de iPhone | [`ios/capturi/`](ios/capturi/) |

![Pagina de supraveghere a agentului: fluxul de decizii cu Acceptă, Respinge și Anulează](docs/prezentare/img/agent-flux.png)

## Problema

- **Clienți pierduți la coadă.** Un bar vede câți a servit, nu câți au plecat de la coadă. În seara simulată, Bar 12 pierde 36% din clienți: 739 din 2.053 pleacă fără să cumpere, după o așteptare de 16 minute.
- **Personal în locul greșit.** Oamenii se mută după ce coada s-a format; până atunci unii stau la porți goale, iar alte porți se blochează.
- **Soluțiile obișnuite sunt scumpe și grele legal.** Camere și hardware în fiecare colț, urmărirea fiecărui om, acorduri GDPR pentru fiecare vizitator.

## Soluția

1. **Colectare ieftină.** O aplicație SwiftUI pe telefoanele pe care oamenii le au deja: cu acordul lor, trimite doar intrări și ieșiri din zone (geofencing, fără poziție continuă). La fiecare intrare, un Raspberry Pi cu radar, fără camere, numără trecerile și sensul lor. Raportul dintre cele două extrapolează eșantionul la tot publicul.
2. **Analiză de un agent AI.** Codul calculează cifrele și detectează situațiile; modelul Claude alege doar dintre acțiunile permise, prin unelte, și explică de ce, cu cifrele pe care se sprijină.
3. **Decizie la om.** Mutările interne care se pot anula se execută singure; tot ce ajunge la vizitatori, orice închidere și orice incident medical sau de securitate cere o apăsare. Rezultatul fiecărei decizii apare pe același card, înainte și după.

Dacă modelul nu răspunde, agentul apare în pauză și dispecerul după reguli lucrează mai departe.

### Ce aduce anticiparea

Aceeași seară simulată (sămânța 12), rulată de trei ori. Scorul îl calculează simulatorul din adevărul lui; agentul nu îl vede.

| Cifra | Fără dispecer | Dispecerul singur | Un răspuns dat la timp |
| --- | --- | --- | --- |
| Cea mai lungă așteptare la Acces rapid Est, la valul de la tren | 1.098 s | 177 s | 22 s |
| Aceeași, cu poarta Vest blocată | 1.150 s | 500 s | 27 s |
| Renunțați la cele două baruri din Arena rămase fără personal | 362 | 389 | 11 |

A treia coloană este un răspuns scris de mână, dat la primul semn: arată cât se poate câștiga prin anticipare, nu ce a făcut agentul. Scorul unei seri întregi cu agentul nu a fost încă măsurat. Detaliile sunt în [`simulator/README.md`](simulator/README.md).

## Ce este în `main`

| Piesă | Ce face | Stare |
| --- | --- | --- |
| Aplicația iOS ([`ios/`](ios/)) | Festivaluri, bilet cu QR, programul cu artiștii favoriți, harta cu aglomerația, geofencing cu coadă offline, inelele de apropiere (5…1 km, doar distanța), povestea „Festivalul tău” la final | Rulează pe iPhone-urile echipei; povestea și zonele de apropiere nu au fost încercate pe teren |
| Backendul ([`backend/`](backend/)) | FastAPI, PostgreSQL cu PostGIS, Redis: ingestia, ocupare, sosiri, timp petrecut, prognoza pe artist, detectorul de situații, bucla agentului, deciziile, chatul, serverul MCP | În `main`; agentul pornește cu `AGENT_ENABLED=1` și cheia Claude în mediu |
| Panourile web ([`web/`](web/)) | Next.js: admin și angajat, harta live, pagina de supraveghere a agentului (flux, porți, scor, chat), vederea pentru parteneri cu export CSV | Live la adresa de mai sus |
| Simulatorul ([`simulator/`](simulator/)) | 6.000 de vizitatori, 177 de puncte de interes, 152 de senzori virtuali de coadă, scenarii (`seara-agent`, `seara-grea`), aplică comenzile agentului și ale omului, calculează scorul serii | Determinist pe sămânță; comparația în trei moduri nu este încă de încredere (#309) |
| Senzorii ([`sensors/`](sensors/)) | Raspberry Pi cu radar la intrare: numără trecerile și sensul, până la trei oameni deodată | Un senzor real la demo |
| MCP ([`docs/13-mcp.md`](docs/13-mcp.md)) | 14 unelte de citire: ocupare, sosiri, prognoze, situația, personalul pe poartă, deciziile agentului, calitatea datelor | Organizatorul întreabă din propriul Claude ce vede în panouri |
| Contractele ([`contracts/`](contracts/)) | OpenAPI, schemele evenimentelor și uneltele MCP; clienții Swift și TypeScript se generează din ele | Sursa unică pentru toate componentele |

Starea detaliată, cu PR-urile și ce nu a fost încă încercat, este în [`docs/01-semifinala.md`](docs/01-semifinala.md).

## Arhitectura

```mermaid
flowchart LR
  app[Aplicația iOS<br/>geofencing, ETA] -->|intrări și ieșiri din zone| api
  pi[Senzor radar la poartă<br/>Raspberry Pi] -->|treceri| api
  sim[Simulator<br/>6.000 de vizitatori] -->|evenimente, tablou operațional| api
  api[Backend FastAPI<br/>PostGIS, Redis] --> agent[Agentul<br/>Claude, prin unelte]
  agent -->|decizii| api
  api -->|comenzi| sim
  api --> web[Panouri Next.js<br/>admin, angajat, live]
  web -->|Acceptă, Respinge, Anulează| api
  api --> mcp[Server MCP<br/>14 unelte de citire]
  mcp --> claude[Claude-ul organizatorului]
```

Totul rulează în Docker (imagini arm64) pe un Mac mini, în spatele unui tunel Cloudflare: [`docs/03-arhitectura-infrastructura.md`](docs/03-arhitectura-infrastructura.md).

## Confidențialitate

- Panourile, MCP și agentul văd doar agregate, niciodată o persoană; orice grup sub 10 persoane se ascunde.
- Telefonul trimite doar intrări și ieșiri din zone și, pe drum, distanța până la festival, nu poziția.
- Senzorii de la porți sunt radare, fără camere.
- Vizitatorul nu primește recompense; beneficiul lui rămâne în aplicație: aglomerația pe zone și povestea serii.

Detaliile: [`docs/10-gdpr-app-store.md`](docs/10-gdpr-app-store.md).

## Cum se rulează local

Cu Docker, din rădăcina repo-ului, pornește panoul, API-ul, simulatorul, baza de date și Redis:

```bash
infra/local.sh porneste   # construiește (prima dată cere internet) și așteaptă să fie totul sănătos
infra/local.sh stare      # containerele și /health
infra/local.sh opreste
```

Apoi `http://localhost:3000`. Fiecare componentă se poate rula și singură; pașii sunt în README-ul ei: [`backend/`](backend/), [`web/README.md`](web/README.md), [`simulator/README.md`](simulator/README.md), [`ios/README.md`](ios/README.md), [`sensors/README.md`](sensors/README.md), [`infra/README.md`](infra/README.md).

## Structura repo-ului

| Director | Ce conține |
| --- | --- |
| [`ios/`](ios/) | Aplicația SwiftUI pentru vizitatori (iOS 17+), proiect generat cu XcodeGen |
| [`backend/`](backend/) | API-ul, ingestia, cifrele, agentul, MCP, migrările și testele |
| [`web/`](web/) | Panourile Next.js |
| [`simulator/`](simulator/) | Simulatorul serii și camera de control |
| [`sensors/`](sensors/) | Codul senzorului de la poartă, pe Raspberry Pi |
| [`contracts/`](contracts/) | OpenAPI, schemele evenimentelor, uneltele MCP |
| [`map/`](map/) | Harta demo comună, `map/demo-map.geojson` |
| [`design/`](design/) | Tokenii de design și machetele |
| [`infra/`](infra/) | Docker Compose, tunelul, rezerva locală |
| [`docs/`](docs/) | Documentația, de la decizii la riscuri, și prezentarea |

## Documentație

| Fișier | Despre |
| --- | --- |
| [`docs/00-rezumat-decizii.md`](docs/00-rezumat-decizii.md) | De ce Nibiru, de ce agent, toate deciziile |
| [`docs/01-semifinala.md`](docs/01-semifinala.md) | Ce intră în demo și starea fiecărei piese |
| [`docs/02-indicatori-si-prognoza.md`](docs/02-indicatori-si-prognoza.md) | Cum se calculează ocuparea, sosirile, timpul petrecut, scalarea, prognoza |
| [`docs/05-localizare-geofencing.md`](docs/05-localizare-geofencing.md) | Zone, ETA, coada offline |
| [`docs/06-backend.md`](docs/06-backend.md) | Modelul de date și endpoint-urile |
| [`docs/07-panouri-web-design.md`](docs/07-panouri-web-design.md) | Panourile și designul |
| [`docs/08-senzori-hardware.md`](docs/08-senzori-hardware.md) | Senzorii de la intrări |
| [`docs/09-simulator-harta-demo.md`](docs/09-simulator-harta-demo.md) | Simulatorul, harta și scenariul demo-ului |
| [`docs/12-agenti-ci.md`](docs/12-agenti-ci.md) | Cum am lucrat cu agenți AI autonomi, CI |
| [`docs/13-mcp.md`](docs/13-mcp.md) | Serverul MCP și agentul de operațiuni |
| [`docs/15-riscuri-surse.md`](docs/15-riscuri-surse.md) | Riscuri, întrebări deschise, surse |

## Cum am lucrat

Fiecare schimbare intră în `main` prin PR: contractul întâi (`contracts/`), un task pe un singur domeniu, testele scrise înainte, verificare independentă și CI pe fiecare PR. `main` ține mereu un demo care merge; ce nu e gata stă în spatele unui feature flag. Regulile sunt în [`CLAUDE.md`](CLAUDE.md) și [`docs/12-agenti-ci.md`](docs/12-agenti-ci.md).

## Licență

[`LICENSE`](LICENSE).
