# Sistemul de design FestFlow

Culorile, tipografia, distanțele, duratele și cuvintele comune panoului, aplicației de iPhone și simulatorului. Baza este un negru cald cu roz. Stilul se confirmă întâi pe panou, apoi trece în celelalte aplicații.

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
| `simulator/` | `generated/tokens.css` | De preluat: variabilele `--ff-*` în locul culorilor din `ui/style.css` |
| `ios/` | `generated/DesignTokens.swift` | De preluat în `ios/project.yml`, ca sursă, fără copie în `ios/` |

Panoul ia literele prin `next/font`.

## Ce ține `tokens.json`

| Grup | Ce este | Unde ajunge |
| --- | --- | --- |
| `color` | Culorile, fiecare cu valoarea de pe tema închisă și de pe cea deschisă | `--ff-*` și `DesignTokens` |
| `story` | Cele șase fundaluri plate ale poveștii „Festivalul tău”, cu textul și accentul fiecăruia | Doar `DesignTokens` |
| `radius` | Razele de colț | `--ff-radius-*` și `DesignTokens` |
| `space` | Distanțele, pe o grilă de 4: 4, 8, 12, 16, 24, 32 | `--ff-space-*` și `DesignTokens` |
| `duration` | Duratele de mișcare, în secunde: rapid, obișnuit, accentuat și cea pentru „Reducere mișcare” | `--ff-duration-*` și `DesignTokens` |
| `type.roles` | Cele șase mărimi de text ale panoului și ale simulatorului | `--ff-*-size` și celelalte |
| `type.ios` | Cele opt roluri de text de pe iPhone, legate de stilurile de text din iOS | Doar `DesignTokens` |
| `words` | Cuvintele comune | Citite direct de pagina `/design` |

Verificarea de contrast din `build.mjs` acoperă textul pe cele trei fundaluri, culorile de date pe card, conturul `outline` pe cele trei fundaluri și textul și accentul fiecărui cadru al poveștii.

## Reguli

- **O culoare are un singur sens.** Rozul e „cu bilet” și acțiunea principală, albastrul deschis e promenada, violetul sunt angajații și prognoza corectată. Verdele, auriul și roșul înseamnă doar încărcarea unei zone.
- **Culoarea nu e niciodată singură.** Lângă ea stă o pictogramă, un cuvânt sau o cifră.
- **Șase mărimi de text**, fiecare cu rolul ei. Nu se adaugă mărimi locale.
- **Trei familii de litere.** Plus Jakarta Sans la titluri și cifre mari, Inter la restul, JetBrains Mono la ore și la etichetele de pe hartă.
- **Cardul:** fundal `surface`, margine de un pixel abia vizibilă, o linie fină de lumină sus. Blocurile din el sunt doar puțin mai deschise.
- **Butoane și etichete pastilă.** Acțiunea principală e roz, cu un degrade abia vizibil; restul au doar contur. O singură acțiune principală pe bloc.
- **Raze de colț:** card 18, bloc din card 14, câmp 12, piese mici 8.
- **Două contururi.** `outline` e conturul butonului secundar și al câmpurilor de pe iPhone, vizibil pe orice fundal. `control` rămâne pentru aleile de pe hartă și pentru câmpurile din panou.
- **Albastrul `position` e doar punctul „ești aici”** de pe hartă.
- **Barele sunt subțiri și rotunjite**, de 4 pixeli.
- **Violetul deschis `glow` e doar lumină de fundal**, niciodată culoare pentru o cifră: seamănă prea mult cu rozul.
- **Cifrele au lățime egală**, ca valorile live să nu miște textul.
- **Aceleași cuvinte peste tot**, cele din lista `words`.

## Ce rămâne diferit

- iPhone-ul păstrează navigarea, pictogramele și scara de text din iOS (rolurile din `type.ios`), plus litere mai mari în povestea „Festivalul tău”. Fundalurile pline de culoare sunt doar acolo, pe bilet și pe coperta poveștii.
- Simulatorul rămâne mai dens, fiind o unealtă de lucru.
- Doar iPhone-ul are temă deschisă. Pe ea rozul e mai închis, altfel nu s-ar citi pe alb.
