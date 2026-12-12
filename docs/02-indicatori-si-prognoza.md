# Indicatori și prognoza orelor de vârf

## Ce măsurăm

Șase indicatori acoperă tot ce ai cerut. Fiecare se calculează din aceleași evenimente brute trimise de telefon: intrări și ieșiri din zone, plus puncte de locație rare.

| Indicator | Cum se obține | La ce folosește |
| --- | --- | --- |
| Sosiri estimate (ETA și volum) | Telefonul anunță când trece prin inele de distanță în jurul locației. Serverul estimează ora sosirii și adună oamenii pe intervale de 15 minute. | Suplimentarea personalului la porți și parcări înainte de val |
| Ocupare live | Intrări minus ieșiri din perimetru, pe eveniment și pe zonă | Câți oameni sunt înăuntru la ora X |
| Plecări și retenție | Ieșiri din perimetru, raportate la programul artiștilor | Cât personal rămâne noaptea; care artiști țin publicul mai mult |
| Timp petrecut | Durata dintre intrare și ieșire: total, pe zonă, pe atracție | Statistici pentru vizitator; valoarea zonelor pentru organizator |
| Promenadă vs. bilet | Contul are sau nu un bilet înregistrat pentru evenimentul zilei | Două publicuri urmărite separat în toate graficele |
| Prognoză pe artist | Preferințele declarate la înregistrarea biletului, corectate cu prezența reală de la evenimentele trecute | Estimarea audienței la ora la care urcă artistul pe scenă |

### Engagement-ul unei zone

Engagement-ul arată cât de mult ține o zonă publicul, față de celelalte. Este partea zonei din toate minutele petrecute în locurile cu acces liber, deci crește și când vin mai mulți oameni, și când stau mai mult.

Panoul compară ultimele 30 de minute cu ora dinainte. Zona este „de promovat” când se îndeplinesc toate condițiile:

- engagement-ul a scăzut cu cel puțin 35%;
- zona este cu acces liber, pentru că în zonele cu bilet nu poate fi invitat oricine;
- zona este sub 50% din capacitate, acum și peste o oră;
- în ora dinainte au fost în zonă, în medie, cel puțin 15 telefoane; sub atât, diferența poate fi întâmplătoare.

Raportarea la restul publicului este esențială: când începe un concert mare sau pleacă lumea, scad toate zonele, dar niciuna nu are o problemă a ei. Pragurile sunt provizorii, alese pe seara simulată, și se schimbă din admin.

Când o zonă ajunge „de promovat”, adminul poate trimite angajați să o promoveze. Dacă este o activare, participanții primesc și o notificare, automat. Ambele sunt descrise în `docs/07-panouri-web-design.md`.

### De la eșantion la cifre reale

Biletele scanate dau numărul real de intrări, iar aplicația vede doar o parte din oameni. Raportul dintre cele două este factorul de scalare: dacă au intrat 1.000 de bilete și aplicația vede 200 de telefoane înăuntru, fiecare telefon reprezintă 5 oameni.

Pe promenadă nu există scanare de bilete. Acolo reperul vine de la senzorii de la intrări: ei numără trecerile reale, iar aplicația arată cum se împart oamenii pe zone. Unde nu există nici senzor, panoul arată doar un indice relativ.

## Prognoza orelor de vârf

Orele de vârf se prezic din două surse care se corectează una pe alta: artiștii aleși la înregistrarea biletului spun când vrea omul să fie acolo, iar ETA-ul spune când ajunge de fapt. Aceasta este piesa centrală a demo-ului.

### Ce face vizitatorul în aplicație

1. Scanează codul QR al biletului. Biletul se leagă de cont și de eveniment.
2. Aplicația îi arată programul acelui eveniment, pe scene și ore.
3. Bifează artiștii care îl interesează și își alege favoritul principal.
4. Primește „seara mea”: la ce oră începe primul lui favorit și când ar trebui să plece ca să ajungă la timp.

Pasul 4 este și motivul pentru care vizitatorul acceptă urmărirea de la distanță: aplicația îi spune dacă ajunge la timp.

### Programul de exemplu: Beach, Please! 2025, Main Stage

Demo-ul încarcă programul anunțat pentru Main Stage la Beach, Please! 2025, toate cele patru zile, 10–13 iulie ([programul pe zile](https://www.euronews.ro/articole/beach-please-2025-bilete-line-up-program-pe-zile-check-in-plata-reguli)). Seara rulată în demo este ziua 3, 12 iulie. Momentele „Special Performance” sunt lăsate deoparte, iar rolurile din ultima coloană sunt presupunerile noastre pentru simulare, nu date reale de audiență.

| Oră | Artist | Rol în simulare |
| --- | --- | --- |
| 18:00 | Badd G | Deschidere, public puțin |
| 18:30 | Candyboii | Incinta începe să se umple |
| 19:05 | Killa Fonic | Primul val de sosiri |
| 20:10 | Oscar | Creștere constantă |
| 21:10 | NAV | Primul artist internațional al serii |
| 22:25 | Lil Tecca | Vârf intermediar |
| 00:00 | A$AP Rocky | Cap de afiș, vârful serii |
| 01:30 | Lil Baby | Al doilea vârf: câți rămân după capul de afiș |
| 02:45 | Albert NBN | Începe golirea |
| 03:20 | NLE Choppa | Public de noapte |
| 04:05 | Lil Pump | Testul pentru personalul de noapte: câți mai sunt după ora 4 |
| 05:00 | IAN | Închidere, curba de golire |

Seara trece de miezul nopții, deci prognoza lucrează pe „seara evenimentului”, de la 18:00 la 06:00, nu pe zile calendaristice.

### Cum se calculează

**Înainte de eveniment, din preferințe.** Fiecare vizitator cu bilet primește o fereastră probabilă de prezență: de la 30 de minute înainte de primul favorit până la 20 de minute după ultimul. Cele două valori sunt de pornire și se pot schimba din admin. Ferestrele adunate dau curba așteptată a publicului, pe intervale de 15 minute, și vârfurile ei. Sosirile așteptate la porți sunt începuturile acestor ferestre.

**În ziua evenimentului, cu ETA.** Pentru fiecare artist, cei care l-au ales se împart în trei stări, iar prognoza se reface la fiecare minut:

| Stare | De unde știm | Cum intră în prognoza de la ora de start |
| --- | --- | --- |
| Înăuntru | Telefonul e în perimetru | Numărat integral |
| Pe drum | Telefonul a trecut un prag de distanță și are ETA | Numărat dacă ETA cade înainte de start; altfel mutat în intervalul în care ajunge |
| Neplecat | Niciun semnal încă | Numărat parțial, cu rata de prezență de bază |

Rezultatul se înmulțește cu factorul de scalare, pentru că nu toți cei cu bilet au aplicația.

### Ce arată panoul și MCP-ul

- **Trei curbe pe același grafic:** publicul prezis din preferințe, prognoza corectată cu ETA și ocuparea măsurată. Diferența dintre ele este dovada că sistemul învață din ce se întâmplă.
- **Un card pe artist:** câți l-au ales, câți sunt înăuntru, câți sunt pe drum și ajung la timp, câți întârzie, câți nu au plecat.
- **Ore de vârf la porți:** intervalele cu cele mai multe sosiri așteptate, cu personalul recomandat.
- **Alerte de abatere:** de exemplu, mulți fani ai capului de afiș au ETA după ora de start, deci vârful de la porți se mută mai târziu.

### Cum se dovedește în demo

Simulatorul dă fiecărui telefon virtual favoriți din acest program și îl face să se poarte în consecință, cu abateri intenționate: unii întârzie, unii nu mai vin, unii rămân și la setul de noapte. Juriul vede prognoza făcută dinainte, apoi sosirile care o confirmă sau o corectează, pe aceeași hartă.
