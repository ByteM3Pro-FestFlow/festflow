# Panouri web și design

## Panoul de staff

Panoul de staff răspunde la o singură întrebare: unde am nevoie de oameni în următoarea oră. Este o pagină web gândită întâi pentru telefon și tabletă și arată doar cifre agregate, niciodată persoane.

- **Ocupare acum:** total în incintă și pe fiecare zonă, pe hartă, colorat după gradul de încărcare față de capacitate. Separat pentru public cu bilet și promenadă.
- **Sosiri estimate:** câți oameni ajung în următoarele 15, 30 și 60 de minute.
- **Plecări:** câți au ieșit în ultima oră și câți au rămas, pe curba nopții.
- **Program:** artiștii care urmează, cu audiența prognozată lângă fiecare.
- **Personal recomandat:** număr de oameni per zonă, calculat dintr-un raport vizitatori per angajat stabilit de admin.
- **Alerte:** zonă peste prag, val de sosiri mai mare decât cel planificat, date mai vechi de câteva minute.
- **Scanare la poartă:** în demo, staff-ul scanează biletele cu camera din browser. Aceste scanări sunt numărătoarea reală față de care se calibrează totul.

În demo nu există roluri: un singur cont vede toate zonele. Numărătorile de la senzorii de la intrări apar lângă estimările din aplicație, ca cele două surse să poată fi comparate direct.

## Panoul de admin

Panoul de admin configurează tot ce văd celelalte două aplicații și produce rapoartele de după eveniment. Nimic din conținut nu este scris în codul aplicației.

| Modul | Ce se poate face |
| --- | --- |
| Evenimente și line-up | Creare festival sau zi de promenadă, artiști, scene, ore |
| Editor de zone | Desenarea poligoanelor pe hartă, tip și capacitate pentru fiecare, praguri de distanță pentru ETA |
| Atracții | Titlu, descriere, galerie foto, program, legarea de o zonă |
| Bilete | Generare de coduri QR pentru demo; import dintr-un sistem extern prin adaptor |
| Praguri și personal | Raportul vizitatori per angajat și pragurile de alertă |
| Rapoarte | Curba de ocupare, retenția după fiecare artist, timp petrecut pe zonă, promenadă vs. bilet, prognoză față de realitate, export CSV |
| Simulator | Pornește și controlează telefoanele și senzorii virtuali: scenariu, viteză de derulare, mutarea unui telefon cu mouse-ul pe hartă |

Simulatorul este obligatoriu pentru pitch. Fără mii de telefoane reale, panourile ar fi goale. Demo-ul bun combină o seară simulată, derulată accelerat, cu 2–3 telefoane reale care se văd mișcându-se pe aceeași hartă.

## Design

Panoul web se construiește din componente gata făcute, pe Tailwind CSS și shadcn/ui, cu piese din [Watermelon UI](https://ui.watermelon.sh/) pentru schelet și animații. Aplicația de iPhone rămâne SwiftUI nativ și preia aceleași culori și aceeași tipografie, pentru că Watermelon UI este o bibliotecă React și nu se poate folosi în Swift.

### Direcția vizuală

Panoul arată ca o cameră de control folosită noaptea: fundal închis, hartă estompată, iar culoarea apare doar unde poartă o informație.

| Element | Alegere | De ce |
| --- | --- | --- |
| Temă | Întunecată implicit: fundal `#0B0D10`, suprafețe `#14171C`, text `#E8EAED` | Se citește ușor noaptea și pe un proiector, iar harta și cifrele ies în față |
| Cu bilet | Violet `#8B7CF6` | O singură culoare, aceeași pe hartă, în grafice și în aplicație |
| Promenadă | Turcoaz `#2DD4BF` | Se distinge clar de violet, inclusiv pentru cei cu deficiențe de vedere a culorilor |
| Încărcarea zonelor | Verde, galben, roșu, folosite doar pentru capacitate | Dacă roșul apare, înseamnă mereu același lucru |
| Cifre | Font monospațiat cu cifre de lățime egală | Contoarele nu „dansează” când se schimbă valorile |
| Mișcare | Punctele alunecă între poziții, contoarele se derulează, datele live pulsează discret | Mișcarea arată că sistemul e viu; nimic decorativ |

Culorile sunt o propunere de pornire și se pot schimba dintr-un singur fișier de variabile.

### Pagina panoului

1. **Bara de sus:** patru cifre mari (în incintă, sosesc în 30 de minute, pleacă pe oră, prospețimea datelor), ora simulată, viteza de derulare și eticheta „date simulate”.
2. **Stânga, două treimi din ecran:** harta, cu zonele colorate după încărcare și telefoanele ca puncte, violet sau turcoaz.
3. **Dreapta:** graficul cu cele trei curbe ale serii, apoi cardurile pe artist, cu artistul care urmează primul.
4. **Jos:** tabelul zonelor: oameni acum, timp mediu petrecut, tendință, numărătoarea senzorului.

Un clic pe o zonă sau pe un artist filtrează toată pagina. Marioneta se activează dintr-un buton de pe hartă.

### De unde vine fiecare piesă

| Piesă | Sursă |
| --- | --- |
| Scheletul paginii, bara laterală, cardurile de cifre | Un șablon de dashboard din Watermelon UI |
| Contoare animate, tranziții, stări de încărcare | Componentele animate din Watermelon UI |
| Butoane, tabele, dialoguri, meniuri | shadcn/ui |
| Grafice | Componenta de grafice din shadcn/ui |
| Hartă | MapLibre GL, cu un stil întunecat propriu |
| Ecranele de iPhone | SwiftUI, Swift Charts și MapKit, cu aceleași culori |

Componentele exacte se aleg la instalare, din catalogul lor. Înainte de a copia cod, verifică licența din repo-ul Watermelon UI: pagina lor spune „gratuit și open source”, dar nu numește licența.

### Cum rămâne designul consecvent când lucrează agenții

- Culorile, razele și spațierile stau într-un singur fișier de variabile; niciun agent nu scrie o culoare direct într-o componentă.
- Componentele de bază se instalează o singură dată, în faza de bază; taskurile ulterioare doar le compun.
- Fiecare PR de interfață atașează o captură de ecran, iar verificatorul o compară cu macheta.
