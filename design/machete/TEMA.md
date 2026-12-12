# Tema unică FestFlow: propunere pentru #166, de văzut în machete

Aceasta este propunerea de temă pentru iPhone, panou și simulator. Machetele din `poze/` o arată pe fiecare ecran cerut de issue-urile cu eticheta `design`. Nimic din ea nu e implementat: după ce un om o aprobă, valorile trec în `design/tokens.json`, iar ecranele se refac în issue-urile lor.

## Deciziile, pe scurt

| Întrebarea din #166 | Decizia propusă |
| --- | --- |
| Ce paletă | Cea din `design/tokens.json`, pe care panoul o folosește deja: negru cald cu roz. Aplicația de iPhone renunță la violet și turcoaz. |
| „Cu bilet” | Roz, `#FFA0D1` pe tema închisă și `#BE185D` pe cea deschisă, la fel în aplicație, panou și simulator. |
| Promenadă | Albastru deschis `#BCE7FF`; pe tema deschisă `#0A759E` (în tokeni e `#0B7FAB`, care are doar 4,2:1 pe fundal). |
| Acțiunea principală | Butonul pastilă roz, cu text închis. O singură acțiune principală pe ecran sau pe card. Butonul negru pe alb dispare. |
| Încărcarea zonelor | Verde, auriu, roșu, doar pentru capacitate. În aplicația de iPhone nu apar deloc. |
| Angajați | Violet `#9B78F5`, doar în panou și în simulator. |
| Literele pe iPhone | Doar litera sistemului (SF Pro), cu stilurile de text din iOS, deci crește cu mărimea aleasă în sistem. Plus Jakarta Sans, Inter și JetBrains Mono rămân pe panou și pe simulator. |
| Litera de afiș (groasă, îngustă, majuscule) | Rămâne în trei locuri: cadrele poveștii „Festivalul tău”, cardul care pornește povestea și numele festivalului de pe bilet. Titlurile de ecran, artiștii din program și etichetele de pe hartă trec pe litera obișnuită. |
| Titlurile ecranelor | Titlul mare al sistemului (34 pt, aldin), care se strânge în bară la derulare. `ScreenHeader` dispare. |
| „Date simulate” | O etichetă pastilă cu contur, în dreapta titlului, pe același loc în toate filele; la derulare rămâne în bară. |
| Bara de file | Cea a sistemului, cu fila aleasă în roz. Etichete: Festivaluri, Bilet, Program, Harta, Al tău. |
| Raze | Card 18, bloc din card 14, câmp și căsuță 12, piese mici 8; butoanele și etichetele sunt pastile. Aceleași pe iPhone și în panou. |
| Distanțe | Grilă de 4: 4, 8, 12, 16, 24, 32. Marginea laterală a ecranului e 16. |
| Durate | Rapid 0,18 s (răspuns la atingere), obișnuit 0,3 s (schimbare de stare), accentuat 0,55 s cu arc (momente rare). Cu „Reducere mișcare”, doar estompare de 0,2 s. |
| Cardul | Fundal `surface`, contur de un pixel, rază 18. Linia de lumină de sus rămâne doar în panou. |
| Fundaluri pline de culoare | Doar pe bilet, pe cardul poveștii și în cadrele poveștii. |
| Tema deschisă | Doar pe iPhone, după setarea sistemului. Panoul și simulatorul rămân închise. |
| Paleta poveștii | Șase fundaluri plate făcute din culorile temei: noapte (negru, text deschis, accent roz), roz, albastru deschis, lila `#C1A5FC`, hârtie `#F8F6FA` (text închis, accent `#BE185D`), indigo `#4C35B8` (text deschis, accent albastru deschis). Fără degradeuri. |
| Ramura `design/ui-comun` | Se închide. Din ea se iau doar literele din `design/fonts/` și pictogramele de hartă din `design/pictograme/`. |

## Rolurile de text pe iPhone

| Rol | Clasa din kit | Stil iOS | Mărime la setarea obișnuită | Unde |
| --- | --- | --- | --- | --- |
| Titlu de ecran | `t-screen` | `.largeTitle`, aldin | 34 | Titlul fiecărei file |
| Cifră mare | `t-figure` | `.largeTitle`, aldin, cifre egale | 34 | Totalul de ore, prețul total |
| Titlu | `t-title` | `.title2`, aldin | 22 | Mesajul principal al unui card, artistul din program |
| Titlu de card | `t-heading` | `.headline` | 17 semialdin | Titlul unui card, textul butoanelor |
| Rând | `t-lead` | `.body` | 17 | Numele unei zone, un rând de listă |
| Text | `t-body` | `.subheadline` | 15 | Explicații, de obicei în culoarea secundară |
| Etichetă | `t-label` | `.caption` | 12 | Legende, etichete pastilă |
| Oră și durată | `t-time` | `.subheadline`, cifre egale | 15 | Ore, durate, prețuri în rânduri |

Povestea are patru roluri separate, pe litera de afiș: `p-figure` (180), `p-hero` (84), `p-title` (48), `p-line` (30). Niciun text nu coboară sub 11 pt.

## Reguli pentru machete

1. Fiecare planșă e un fișier HTML în `planse/`, cu `<link rel="stylesheet" href="../kit/theme.css">` și `<meta name="shot" content="LĂȚIMExÎNĂLȚIME">`. Modelul este `planse/00-exemplu.html`.
2. Poza se face cu `kit/shot.sh planse/nume.html poze/nume.png`. Înălțimea din `meta` trebuie să cuprindă toată planșa.
3. **Nicio valoare proprie.** Culorile, mărimile de text, razele și distanțele vin din variabilele și clasele din `kit/theme.css`. Stilurile locale ale planșei sunt doar pentru așezare. Dacă lipsește o piesă din kit, se scrie local din aceleași variabile și se spune în raport.
4. `kit/theme.css` nu se modifică.
5. Pictogramele sunt SF Symbols adevărate, în `kit/symbols/`. Una nouă se adaugă cu `swift kit/sf.swift kit/symbols <nume>`.
6. Harta e `kit/harta.svg`, pusă direct în pagină; centrele zonelor și punctele de interes sunt în `kit/harta.json`.
7. Textele sunt în română, cu diacritice, și folosesc cuvintele din `design/tokens.json` („Date simulate”, „Cu bilet”, „Promenadă”). Conținutul vine din aplicația reală (`ios/FestFlow/Services/SampleFestivalService.swift` și ecranele din `ios/FestFlow/Features/`), nu se inventează.
8. Bara de stare arată 9:41, semnal complet, baterie plină.
9. Fiecare stare importantă apare pe tema închisă; ecranul principal apare și pe cea deschisă.
