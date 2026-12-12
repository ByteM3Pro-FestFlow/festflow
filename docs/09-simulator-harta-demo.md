# Simulare și harta demo

Demo-ul folosește trei feluri de „telefoane”, de la multe și virtuale la puține și reale, toate vizibile pe aceeași hartă demo. Cheia este ca telefoanele virtuale să ruleze același cod de localizare ca iPhone-ul.

## Același cod pe iPhone și în simulator

Logica de localizare se împarte în două pachete:

- `LocationCore` este Swift pur: în ce zonă cade un punct, regulile de confirmare, vizitele, coada offline. Nu știe nimic despre iOS.
- `LocationEngine` este stratul subțire de iOS care ia punctele din Core Location și le dă nucleului.

Swift rulează și pe Linux, deci simulatorul de flotă pornește mii de instanțe `LocationCore` în Docker, pe Mac mini, fiecare alimentată cu un traseu în loc de GPS. Ce apare în panou pentru un telefon virtual este exact ce ar produce un iPhone pe același traseu.

## Cele trei feluri de telefoane

| Fel | Ce este | Câte | Ce demonstrează |
| --- | --- | --- | --- |
| Flotă virtuală | Telefoane virtuale conduse de un scenariu: sosesc, își aleg destinațiile după preferințe, stau, pleacă | Sute sau mii | Volumul: ocupare, sosiri, plecări, prognoze |
| Telefon „marionetă” | Un telefon virtual pe care îl tragi cu mouse-ul pe hartă, direct în panou | 1–3 | Cauză și efect, pe loc: îl muți de la bar la scenă, cronometrul unei zone se oprește și pornește al celeilalte |
| iPhone real cu locație simulată | Aplicația adevărată, pe un iPhone ținut în mână, cu un traseu GPX redat din Xcode | 1–2 | Că aplicația reală face același lucru: statisticile personale se schimbă pe ecranul telefonului |

Pentru al treilea fel, iPhone-ul trebuie pornit din Xcode, de pe un Mac cu macOS; Xcode îi dă telefonului coordonatele din fișierul GPX în locul GPS-ului.

## Harta

Demo-ul folosește o hartă proprie, reconstituită după harta oficială NIBIRU 2026 ([nibiru.net/harta](https://nibiru.net/harta)): aceleași locații, aceleași două intrări și aceleași alei principale, simplificate în zone destul de mari pentru GPS. Nu este planul oficial, dar echipa Nibiru își recunoaște complexul în ea.

![Harta demo · 9 zone, 177 de puncte de interes, 3 senzori, la scară](../map/demo-map.svg)

Cum e gândită:

- **La scară, pe locul real.** Complexul are cam 575 pe 460 m și este așezat peste conturul real de lângă Costinești, rotit cu 20° față de nord, ca pe harta oficială. Cea mai mică zonă, The Fool, are 41 m lățime, deci toate sunt peste pragul de 30–40 m cerut de GPS.
- **Nouă zone.** Nibiru Arena, Scena centrală, Berăria, The Fool, Hype Play, Parcul de distracții, Muzeul Planetelor, Space Theatre și Food Corner. Standurile lipite din Food Corner și Fashion Street sunt o singură zonă.
- **Puncte de interes.** Standurile, toaletele, barurile și activările partenerilor de pe harta oficială, 177 în total, sunt puncte, nu zone: un stand de 5 m este sub ce poate deosebi GPS-ul. Se arată pe hartă și se leagă de zona în care se află, dar nu produc vizite; lista, categoriile și ce se poate măsura corect la ele sunt în `map/README.md`.
- **Două publicuri.** Arena și The Fool (sala de comedie) cer bilet; restul e acces liber. Un telefon fără bilet care intră în Arena e un caz de test, nu o eroare.
- **Promenada.** Tot ce este în perimetru și nu ține de o zonă este promenadă cu acces liber.
- **Trei senzori.** Câte unul la cele două intrări în complex (Vest, dinspre calea ferată, și Est, dinspre mare) și unul la poarta Arenei. La demo, unul dintre ei este cel real.
- **Perimetrul.** Linia întreruptă este geofence-ul: în afara ei, un vizitator fără bilet nu este urmărit deloc.
- **Aleile.** Bulevardul de nord, bulevardul de est și axa centrală leagă cele două intrări; fiecare zonă se leagă de ele printr-o alee scurtă. Telefoanele virtuale merg doar pe alei, cu viteză de pieton și cu o eroare GPS adăugată de 5–15 m.

Harta este definită în metri, față de un punct de ancorare, și se exportă ca GeoJSON pentru aplicație, simulator și panouri. Ancora se poate muta: pe coasta de lângă Costinești, ca să arate ca locul real, sau peste un spațiu deschis de lângă hackathon, ca cele două iPhone-uri să poată fi plimbate efectiv prin zone.

## Scenariul unei seri

Un fișier de scenariu descrie seara: câți vizitatori, câți cu bilet și câți doar pe promenadă, curba sosirilor, programul artiștilor și preferințele fiecărui vizitator virtual. Simulatorul o derulează accelerat, de exemplu o seară întreagă în 10 minute.

Fiecare vizitator virtual decide singur unde merge: la scenă când cântă un artist favorit, la bar între concerte, spre ieșire după ultimul favorit. Așa prognoza pe artist poate fi comparată în demo cu „realitatea” simulată.

În scenariu se pot injecta incidente: rețeaua cade trei minute, un artist întârzie, o poartă se închide. Același scenariu fix este și testul de aur din CI.

## Desfășurarea demo-ului

1. Pornește seara simulată. Panoul arată valul de sosiri din ETA înainte ca telefoanele să ajungă la porți.
2. La intrare, senzorul real numără când trece cineva prin fața lui; senzorii virtuali acoperă restul porților.
3. Muți un telefon marionetă dintr-o zonă în alta și timpul petrecut se schimbă pe loc.
4. Cele două iPhone-uri reale parcurg trasee GPX diferite, unul cu bilet și unul doar pe promenadă, și își arată statisticile pe ecran.
5. Tai rețeaua telefoanelor virtuale. Când revine, panoul se completează retroactiv din cozile offline.
6. Întrebi Claude, prin MCP, câți oameni sunt la Scena centrală și cât stau în medie. Răspunsul are aceeași cifră ca panoul.

Panourile marchează vizibil datele ca simulate, ca nimeni din echipa Nibiru să nu le ia drept cifre reale ale complexului. Ca rezervă, tot sistemul poate rula local pe un laptop, fără tunel, dacă internetul de la hackathon cade.
