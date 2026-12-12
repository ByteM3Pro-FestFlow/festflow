# Sistemul de design FestFlow

Culorile, tipografia și cuvintele comune panoului, aplicației de iPhone și simulatorului. Baza este un negru cald cu roz. Stilul se confirmă întâi pe panou, apoi trece în celelalte aplicații.

Sursa este `tokens.json`. Pagina `/design` din panou arată tot ce e în ea, cu piesele reale.

## Cum se schimbă ceva

1. Schimbi valoarea în `tokens.json`.
2. Rulezi:

   ```bash
   node design/build.mjs
   ```

   Comanda refuză o culoare cu contrast prea mic. Cu `--check` doar verifică dacă fișierele generate sunt la zi.
3. Pui în același PR și fișierele din `generated/`.

## Cum se folosește

| Aplicație | Fișier | Cum |
| --- | --- | --- |
| `web/` | `generated/tokens.css` | Importat deja în `web/src/app/globals.css` |
| `simulator/` | `ui/stil/` | Copii scrise de `build.mjs`: culorile, literele și pictogramele. Pagina lui servește doar fișierele din `ui/` |
| `ios/` | `generated/DesignTokens.swift`, `generated/Pictograme.xcassets` și `fonts/` | Puse în aplicație din `ios/project.yml`; `Design/Theme.swift` spune ce rol are fiecare culoare |

`fonts/` ține literele pentru aplicația de iPhone și simulator, cu licențele lor (OFL). Panoul le ia prin `next/font`.

`pictograme/` ține pictogramele hărții, din Lucide (licența e lângă ele). Panoul folosește aceleași desene prin `lucide-react`.

`previzualizare-iphone.html` desenează ecranele aplicației în browser, din aceleași fișiere, pentru cine nu are Xcode. Se deschide printr-un server local pornit din rădăcina repo-ului, de exemplu `python -m http.server 4180 --bind 127.0.0.1`. Este scrisă de mână: când se schimbă un ecran în `ios/`, se schimbă și aici.

## Reguli

- **O culoare are un singur sens.** Rozul e „cu bilet” și acțiunea principală, albastrul deschis e promenada, violetul sunt angajații și prognoza corectată. Verdele, auriul și roșul înseamnă doar încărcarea unei zone.
- **Culoarea nu e niciodată singură.** Lângă ea stă o pictogramă, un cuvânt sau o cifră.
- **Șase mărimi de text**, fiecare cu rolul ei. Nu se adaugă mărimi locale.
- **Trei familii de litere.** Plus Jakarta Sans la titluri și cifre mari, Inter la restul, JetBrains Mono la ore și la etichetele de pe hartă.
- **Cardul:** fundal `surface`, margine de un pixel abia vizibilă, o linie fină de lumină sus. Blocurile din el sunt doar puțin mai deschise.
- **Butoane și etichete pastilă.** Acțiunea principală e roz, cu un degrade abia vizibil; restul au doar contur. O singură acțiune principală pe bloc.
- **Raze de colț:** card 18, bloc din card 14, câmp 12.
- **Barele sunt subțiri și rotunjite**, de 4 pixeli.
- **Violetul deschis `glow` e doar lumină de fundal**, niciodată culoare pentru o cifră: seamănă prea mult cu rozul.
- **Degradeul e rezervat** pentru butonul principal, bilet și cadrele poveștii de pe iPhone.
- **Cifrele au lățime egală**, ca valorile live să nu miște textul.
- **Aceleași cuvinte peste tot**, cele din lista `words`.

## Harta

Este aceeași în toate aplicațiile, desenată din `map/demo-map.geojson`, fără hărți de pe internet:

- rotită cu 20°, ca zonele să stea drepte, pe un fundal cu o grilă rară de puncte;
- perimetrul e o linie întreruptă, iar aleile au lățimea reală;
- în panou și în simulator, zona e verde sub 80%, aurie până la 100% și roșie peste; cu cât e mai plină, cu atât umplerea și haloul sunt mai intense. Fără cifră, zona e gri;
- în aplicația de iPhone, zona e roz dacă se intră cu bilet și albastră dacă are acces liber. Gradul de aglomerație nu apare: e o informație pentru echipă;
- punctele de interes sunt pictograme gri într-un cerc. Când nu încap toate, rămân în ordinea: medical, toalete, activări, experiențe, servicii, băuturi, mâncare, magazine;
- intrarea e un cerc cu eticheta deasupra. Intrarea angajaților nu apare în aplicația vizitatorilor;
- zona aleasă are conturul alb.

Telefoanele se văd ca puncte doar în panou și în simulator. Vizitatorul nu vede unde sunt ceilalți.

## Ce rămâne diferit

- iPhone-ul păstrează navigarea, pictogramele și scara de text din iOS, plus litere mai mari în povestea „Festivalul tău”. Fundalurile pline de culoare sunt doar acolo, pe bilet și pe coperta poveștii.
- Simulatorul rămâne mai dens, fiind o unealtă de lucru.
- Doar iPhone-ul are temă deschisă. Pe ea rozul e mai închis, altfel nu s-ar citi pe alb.
