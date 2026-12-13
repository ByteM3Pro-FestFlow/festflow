# Senzorul FestFlow

Un Raspberry Pi 4 cu un radar HLK-LD2450 și un laser VL53L0X, fără camere, plus o aplicație de iPhone care citește cifrele de la el (`ios/`, în acest director). Are două moduri, alese din aplicație:

| Mod | Ce face | Unde ajung cifrele |
| --- | --- | --- |
| **Poartă** | Numără trecerile, cu sensul (intrare sau ieșire) | În aplicație și la API (`POST /v1/sensor-readings`) |
| **Coadă la bar** | Numără oamenii la coadă, serviții și estimează așteptarea | Doar în aplicație; contractele nu au date de coadă |

## Cum se montează

```
POARTĂ (privită de sus)                 COADĂ LA BAR

  perete ───────────────────             o   o   o   [comandă] |BAR|
    afară   ──►  om  ──►   înăuntru                               ▲ radar + laser pe tejghea,
  ──────────────▲────────────               privesc în lungul cozii, la 1–1,5 m
           radar + laser, privesc de-a curmezișul
```

La poartă, trecerea trebuie să fie mai îngustă de circa 1,2 m (raza utilă a laserului). Laserul numără, radarul spune în ce parte a mers omul. Dacă sensul iese invers, pornește „Inversează intrare / ieșire” din Reglaje.

Unitatea de demo nu are laser: numără doar radarul (vezi „Fără laser” mai jos). Atunci așaz-o cu 30–50 cm în spatele marginii trecerii, nu chiar pe margine. Radarul vede un evantai de ±60°, deci la 30 cm de el vede doar o fâșie de vreo 50 cm de fiecare parte a liniei, iar cine trece repede pe lângă unitate iese din evantai înainte să fie văzut destul de departe de linie.

## Cablaj

Pinii sunt cei fizici de pe Pi. Urmează etichetele de pe placa radarului, nu culorile firelor.

| Radar LD2450 | Pi 4 | | Laser VL53L0X | Pi 4 |
| --- | --- | --- | --- | --- |
| 5V | pin 2 | | VIN | pin 1 (3,3 V, nu 5 V) |
| GND | pin 6 | | GND | pin 9 |
| TX | pin 10 (RXD) | | SDA | pin 3 |
| RX | pin 8 (TXD) | | SCL | pin 5 |

## Instalare pe Pi

Codul ajunge pe Pi de pe laptop, din rădăcina repo-ului (prima dată se oprește după copiere și spune ce lipsește):

```bash
bash sensors/deploy.sh <utilizator>@bytem3pro.local
```

Apoi, o singură dată, pe Pi:

```bash
cd ~/festflow-sensor
bash setup.sh
sudo reboot
~/festflow-sensor-env/bin/python festflow_sensor.py --check
bash install-service.sh
```

După aceea, orice schimbare ajunge pe Pi cu aceeași comandă `deploy.sh`: copiază `sensors/` în `~/festflow-sensor` (fără aplicația de iPhone și fără teste), instalează pachetele, repornește serviciul și arată dacă radarul, laserul și trimiterea la server merg. Reglajele salvate (`settings.json`) și `/etc/festflow-sensor.env` rămân neatinse. Scriptul îl rulează un om; agenții nu fac deploy.

`install-service.sh` adaugă și regula `/etc/sudoers.d/festflow-sensor`, prin care `deploy.sh` pornește, oprește și repornește serviciul fără parolă; alte comenzi sudo cer parola ca înainte. Tot el face pe Pi fișierul `/etc/festflow-sensor.env` (nu intră în repo, îl citește doar root) cu cheia pentru aplicație și o afișează o dată. Pentru trimiterea la server, adaugă în el, cu `sudo nano /etc/festflow-sensor.env`, apoi `sudo systemctl restart festflow-sensor`:

```
FESTFLOW_API_URL=https://api.andreinita.com
FESTFLOW_TOKEN=<tokenul API>
FESTFLOW_SENSOR_ID=senzor-poarta-personal
```

`FESTFLOW_SENSOR_ID` este un senzor din harta demo. La demo unitatea stă la intrarea personalului (`senzor-poarta-personal`): simulatorul nu trimite pe nimeni și nicio citire acolo, deci panoul arată doar ce numără ea. La celelalte porți, citirile ei s-ar aduna cu cele virtuale.

Fără laser (unitatea de demo nu are, sau laserul nu răspunde), adaugă `FESTFLOW_NO_LASER=1` în același fișier: radarul numără singur, iar aplicația nu mai arată laserul ca defect. Fără această linie, unitatea trece oricum singură pe radar când nu găsește laserul. Regulile numărătorii doar cu radarul:

- O trecere este un om care ajunge de pe o parte a liniei din fața unității pe cealaltă, la cel puțin 40 cm de linie de fiecare parte, în cel mult 3 secunde. Cine stă lângă unitate și se mișcă puțin nu e numărat.
- Fiecare om are urma lui, până la cele trei ținte ale radarului. Doi oameni alăturați, unul în spatele altuia sau care se încrucișează sunt tot atâtea treceri, fiecare cu sensul ei. Urma ține minte și viteza omului, deci doi oameni care se încrucișează nu își schimbă urmele între ei, iar un cadru pierdut de radar nu rupe urma.
- Două ținte la mai puțin de 25 cm una de alta sunt același om, văzut de radar de două ori.
- O urmă care dispare după ce a trecut de linie cu cel puțin 15 cm, mergând mai departe, este o trecere: omul a ieșit din evantaiul radarului.
- În `/data`, `inferred` numără trecerile la care urma a lipsit mai mult de un sfert de secundă cât a traversat sau a dispărut după linie; restul sunt urmărite cap-coadă. `groups` numără dățile în care au trecut împreună doi sau trei oameni, iar `saturated` spune că radarul a avut trei ținte în trecere, deci cifra este un minim.

Ora citirilor: Raspberry Pi 4 nu are ceas cu baterie, iar pornit fără internet ține ora de la ultima oprire. De aceea Pi-ul trimite doar după ce ceasul e sigur: sincronizat prin NTP sau, dacă rețeaua blochează NTP, corectat după antetul `Date` de la `/health` al API-ului. Până atunci trecerile așteaptă pe Pi cu momentul lor, iar aplicația arată „Ceasul Pi-ului nu e sincronizat”.

Aplicația citește datele de la `http://<nume-pi>.local:8080/data`. Reglajele și resetarea merg doar prin `POST /set` și `POST /reset`, cu cheia din `FESTFLOW_KEY` în antetul `X-Festflow-Key`; altfel Pi-ul răspunde 401. Oricine din Wi-Fi-ul festivalului poate citi `/data`, dar nu poate goli contorul în timpul demo-ului. Fără `FESTFLOW_KEY`, doar Pi-ul însuși (127.0.0.1) poate schimba ceva, deci simulatorul de pe laptop merge fără cheie. Cheia, mai târziu: `sudo grep FESTFLOW_KEY /etc/festflow-sensor.env`.

## Rețeaua

Laptopul, telefonul cu aplicația și Pi-ul trebuie să fie în aceeași rețea. Pi-ul echipei se numește `bytem3pro` și se găsește ca `bytem3pro.local`.

- **Aplicația găsește singură unitatea.** Unitatea se anunță în rețea ca `_festflow-senzor._tcp` (Bonjour), cu adresa IP, portul și senzorul. Dacă aplicația nu primește date de la adresa din Reglaje, trece singură pe o unitate găsită; în Reglaje, la „Găsite în rețea”, poți alege alta. Anunțul se reface când Pi-ul schimbă rețeaua și dispare când serviciul se oprește. Cere pachetul `zeroconf` (din `requirements.txt`); fără el, unitatea merge, dar adresa se scrie de mână. Pe Wi-Fi-ul sălii, anunțul poate ajunge la telefon chiar dacă conexiunile nu trec (vezi mai jos).

- **Găsește Pi-ul**, de pe laptop: `python3 sensors/find_pi.py`. Întreabă rețeaua ce Raspberry Pi-uri se anunță (după adresa lor hardware) și arată adresa, dacă aplicația răspunde și comanda SSH. Pe un hotspot încearcă și fiecare adresă; pe Wi-Fi-ul mare al sălii, nu atinge dispozitivele altora.
- **SSH fără parolă:** o dată, de pe laptop, `ssh-copy-id <utilizator>@bytem3pro.local`; cere parola Pi-ului o singură dată.
- **Hotspotul ca rezervă:** pe Pi, o dată, `bash network.sh`. Salvează hotspotul telefonului cu prioritate mai mică decât Wi-Fi-ul sălii, deci Pi-ul trece singur pe el când nu găsește altă rețea cunoscută. Ca să treacă acum: `sudo nmcli connection up festflow-hotspot`. Dacă Pi-ul nu vede hotspotul unui iPhone, pornește „Maximizează compatibilitatea” la Hotspot personal.
- **Datele vin pe loc.** Aplicația ține deschisă o singură conexiune (`GET /stream`), pe care Pi-ul trimite fiecare cadru radar, cel puțin o dată pe secundă. Dacă se rupe, o reface singură; abia după două încercări eșuate la rând arată că legătura s-a pierdut. `install-service.sh` oprește economia de energie a Wi-Fi-ului pe Pi, altfel cadrele ajung în rafale.
- **Wi-Fi-ul sălii poate izola dispozitivele:** se văd prin mDNS, dar conexiunile nu trec. Atunci mută pe hotspot Pi-ul și tot ce trebuie să ajungă la el. Pe hotspot, Pi-ul are și internet pentru trimiterea la server.
- **Din orice rețea (opțional):** Tailscale pe Pi și pe laptopuri (`curl -fsSL https://tailscale.com/install.sh | sh`, apoi `sudo tailscale up --ssh`, cu contul echipei). Așa SSH merge indiferent în ce rețea e fiecare.

## Aplicația de iPhone

Aplicație SwiftUI separată de cea a vizitatorilor, pentru echipa care stă lângă senzor. Are două file:

- **Numărare:** modul ales pe Pi (poartă sau coadă la bar) și cifrele lui.
- **Senzori:** ce văd senzorii, fără numărătoare: oamenii văzuți de radar, ca dintr-o cameră pusă în locul unității și de sus, conul laserului cu distanța măsurată și zona pe care o numără modul activ. Folosește-o la montaj, ca să îndrepți unitatea. Folosește culorile din `ios/FestFlow/Design/Theme.swift` și semnarea din `ios/Config/Base.xcconfig`. Ai nevoie de Xcode și XcodeGen. Din `sensors/ios/`:

```bash
xcodegen generate && open SenzorFestFlow.xcodeproj
```

Alege iPhone-ul (sau un simulator) și apasă Run. Instalarea pe un telefon are aceiași pași ca în `ios/README.md`. La prima pornire iOS cere acces la rețeaua locală: permite-l. Aplicația caută singură unitatea în rețea; dacă nu o găsește, în Reglaje scrie adresa Pi-ului (implicit `bytem3pro.local`, Pi-ul echipei; în simulator `127.0.0.1`). Tot în Reglaje se scrie cheia pentru reglaje. Cheia stă în Keychain-ul telefonului.

Telefonul și Pi-ul trebuie să fie în aceeași rețea; vezi „Rețeaua”.

## Fără senzori, pe un laptop

```bash
python3 festflow_sensor.py --simulate --host 127.0.0.1
```

Pornește aplicația în simulatorul de iPhone: se leagă singură la `127.0.0.1` și arată „Date demo”. Citirile trimise la server (dacă sunt setate variabilele de mai sus) au `virtual: true`.

## Înregistrare și reluare

Ce văd senzorii se poate înregistra la poartă și relua apoi pe laptop, fără hardware, prin aceeași logică de numărare. Așa reglajele se fac pe date reale, fără să mai stăm la poartă.

```bash
# pe Pi, cu serviciul oprit (sudo systemctl stop festflow-sensor):
~/festflow-sensor-env/bin/python festflow_sensor.py --record poarta-1.jsonl.gz --note "poarta arena, 50 de treceri"
# Ctrl+C la sfârșit; apoi, pe laptop:
scp <utilizator>@<pi>.local:festflow-sensor/poarta-1.jsonl.gz sensors/tests/recordings/
python3 sensors/festflow_sensor.py --replay sensors/tests/recordings/poarta-1.jsonl.gz --truth "in=25,out=25"
python3 sensors/festflow_sensor.py --replay sensors/tests/recordings/poarta-1.jsonl.gz --accept
```

`--truth` scrie în înregistrare ce s-a numărat de mână, iar `--replay` arată eroarea față de el. `--accept` blochează cifrele de azi: de acum, `tests/test_recordings.py` cere ca reluarea să dea exact aceste cifre, deci pică dacă o schimbare din `gate.py` sau `bar.py` schimbă numărătoarea. Dacă schimbarea e voită (o îmbunătățire), înregistrarea se acceptă din nou. Un minut de înregistrare are cam 10 KiB comprimat. `sim-gate` și `sim-bar` din `tests/recordings/` sunt făcute de simulator (`python3 tests/test_recordings.py --make-samples`), nu de senzori reali.

### Calibrarea pentru oameni care trec împreună

Numărarea a doi sau trei oameni dintr-o singură întrerupere a razei se verifică pe patru înregistrări scurte, fiecare cu `--truth`:

1. 20 de treceri singure, în ambele sensuri: nicio trecere nu are voie să iasă dublă.
2. 10 treceri câte doi, umăr la umăr, la distanțe diferite între ei: arată de la ce distanță îi mai desparte radarul.
3. 10 treceri câte doi în șir lipit: dau lungimea de la care se pornește `TRAIN_MM` în `gate.py` (acum 0, adică oprit).
4. 10 treceri în care unul intră când altul iese.

`/data` arată, pe lângă totaluri: `now` (câți oameni vede radarul în dreptul razei), `groups` (întreruperi cu doi sau trei oameni), `inferred` (treceri văzute de un singur senzor sau deduse) și `saturated` (trei ținte în trecere: cifra este un minim).

## Cod și teste

| Fișier | Ce ține |
| --- | --- |
| `festflow_sensor.py` | Pornirea, alegerea modului și API-ul pentru aplicație (`GET /data`, `GET /stream` cu fiecare cadru pe loc, `POST /set`, `POST /reset` cu cheie) |
| `deploy.sh` | Trimite codul de pe laptop pe Pi și repornește serviciul |
| `deploy_status.py` | Linia de stare de la sfârșitul deploy-ului; așteaptă până la 15 s primul răspuns al serverului |
| `advertise.py` | Anunțul Bonjour prin care aplicația găsește unitatea (`--no-announce` îl oprește) |
| `find_pi.py` | Găsește Pi-ul în rețeaua laptopului |
| `network.sh` | Pe Pi: hotspotul telefonului ca rețea de rezervă |
| `drivers.py` | Radarul (UART, 256000 baud) și laserul (I2C) |
| `gate.py` | Numărătoarea de la poartă |
| `bar.py` | Logica cozii de la bar |
| `uplink.py` | Trimiterea la API: ferestre de 5 s, semn de viață, coadă în memorie, ora verificată înainte de trimitere |
| `simulate.py` | Scenele simulate |
| `recording.py` | Înregistrarea și reluarea (`--record`, `--replay`) |
| `tests/recordings/` | Înregistrările pentru testele de aur |
| `ios/` | Aplicația de iPhone și testele ei |

```bash
python3 tests/test_gate.py
python3 tests/test_bar.py
python3 tests/test_uplink.py
python3 tests/test_recordings.py   # testele de aur
python3 tests/test_serial.py   # cere pyserial
python3 tests/test_advertise.py   # cere zeroconf
python3 tests/test_stream.py
python3 tests/test_deploy_status.py   # ~10 s, pornește unitatea simulată
xcodebuild test -project ios/SenzorFestFlow.xcodeproj -scheme SenzorFestFlow -destination 'platform=iOS Simulator,name=iPhone 17'
```

Dacă schimbi forma răspunsului `/data`, schimbă și `ios/Sources/SensorData.swift` și exemplele din testele ei.

## Limite

- Codul nu a fost încă rulat pe senzorii reali, iar aplicația nu a fost încă instalată pe un iPhone: pragurile din `gate.py` și `bar.py`, semnul axei x a radarului și citirea laserului trebuie verificate pe Pi.
- Doi sau trei oameni care trec împreună sunt numărați separat doar dacă radarul îi vede ca ținte diferite; cât de aproape pot fi unul de altul ca să-i mai despartă nu s-a măsurat încă pe radarul real. Doi oameni lipiți, văzuți ca o singură țintă, rămân o trecere: regula pentru șir (`TRAIN_MM` din `gate.py`) este oprită până la calibrare.
- Cu trei ținte în trecere radarul este la limită: cifra este un minim, iar `saturated` din `/data` o spune.
- Doar cu radarul, numărătoarea a fost măsurată numai pe un radar simulat (10 cadre pe secundă, ținte care tremură cu 8 cm, 15% din cadre pierdute, evantai de ±60°, cel mult trei ținte): la o poartă cu 12 sosiri pe minut, dintre care un sfert perechi, iese cu circa 6% mai puțin decât realitatea; înainte de urmele cu viteză ieșea cu circa 15% mai puțin. Cu 30 de sosiri pe minut sunt des peste trei oameni în evantai și iese cu circa 15% mai puțin. Pe radarul adevărat cifrele vor fi altele; se măsoară cu `--record` și `--truth`.
- Doar cu radarul, cine trece repede (1,4 m/s) la 30 cm de unitate este pierdut cam o dată din zece; de la 45 cm în sus, sub o dată din o sută. De aceea unitatea stă cu 30–50 cm în spatele marginii trecerii.
- Doar cu radarul, cine intră cu cel puțin 15 cm peste linie, se oprește acolo și se întoarce este numărat ca o trecere.
- Radarul vede cel mult trei ținte; o coadă de peste 4–6 oameni iese subnumărată.
- Citirile netrimise de mai mult de 10 secunde se scriu în `queue.json`, lângă `settings.json`, și se reiau la pornire; cu rețea, pe card nu se scrie nimic. După o repornire a Pi-ului se trimit doar cele al căror moment era deja știut: dacă Pi-ul nu și-a verificat ora deloc de la pornire și apoi repornește, citirile acelea se numără la `lost` în `/data` și nu pleacă cu o oră greșită. Coada ține 5.000 de citiri (aproape 7 ore fără rețea); peste atât, cele mai vechi se pierd și se numără tot acolo.
- Laserul VL53L0X măsoară o singură distanță, nu o imagine de adâncime. O imagine reală ar cere un senzor ToF cu mai multe zone, de exemplu VL53L5CX (8×8).
- Vederea „din unitate” presupune unitatea la 1,2 m și oameni de 1,75 m; arată unde sunt oamenii, nu cum arată.
