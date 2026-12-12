# Harta demo FestFlow

Harta comună a demo-ului: zonele, perimetrul, porțile, senzorii, aleile și punctele de interes ale complexului (standuri, toalete, activări ale partenerilor). O folosesc aplicația iOS, backend-ul, panourile web și simulatorul. Stă aici, în afara oricărei componente, ca fiecare să o poată citi direct.

**Fișierul de folosit este `demo-map.geojson`.** Celelalte două sunt sursa lui și un desen de verificare.

![Harta demo](demo-map.svg)

| Fișier | Ce este |
| --- | --- |
| `demo-map.geojson` | **Harta de folosit**: exportul în WGS84, pentru aplicație, backend, panouri și simulator. Generat. |
| `demo-map.toml` | Sursa, în metri. Singurul fișier care se editează de mână. |
| `demo-map.svg` | Desenul la scară, pentru verificare și documentație. Generat. |

Harta este reconstituită după harta oficială NIBIRU 2026 ([nibiru.net/harta](https://nibiru.net/harta)) și așezată peste locul real de lângă Costinești: un complex de circa 575 × 460 m, 9 zone, două intrări în complex și poarta Arenei, fiecare cu senzorul ei, perimetrul ca geofence, aleile principale și 177 de puncte de interes: standurile, toaletele, barurile și activările partenerilor, prea mici pentru a fi zone. Nu este planul oficial.

| Zonă | Id | Pe harta oficială | Tip | Bilet | Mărime | Capacitate |
| --- | --- | --- | --- | --- | --- | --- |
| Nibiru Arena | `arena` | A | scenă | **da** | 132 × 116 m | 30.000 |
| Scena centrală | `scena-centrala` | B, Nibiru Central Stage | scenă | nu | 119 × 70 m | 5.000 |
| Berăria Nibiru | `beraria` | C | bar | nu | 52 × 61 m | 1.000 |
| The Fool | `sala-comedie` | D, sala de stand-up | scenă | **da** | 93 × 41 m | 800 |
| Hype Play | `loc-joaca` | E | atracție | nu | 78 × 110 m | 1.500 |
| Parcul de distracții | `parc-distractii` | F | atracție | nu | 94 × 53 m | 1.500 |
| Muzeul Planetelor | `muzeul-planetelor` | G, cu Expo Reptile și The Bus | atracție | nu | 191 × 178 m | 3.000 |
| Space Theatre | `space-theatre` | I, cu Piațeta Nibiru | atracție | nu | 59 × 42 m | 500 |
| Food Corner | `food-corner` | standurile de mâncare și Fashion Street | standuri | nu | 182 × 75 m | 3.000 |

Tot ce este în perimetru și nu ține de o zonă este promenadă cu acces liber; nu există o zonă „promenadă”.

Porți, fiecare cu senzorul ei: `poarta-vest` (accesul rapid dinspre calea ferată, în nord-vest), `poarta-est` (accesul rapid dinspre mare, în sud-est), amândouă pe perimetru, și `poarta-arena`.

## Puncte de interes

Tot ce apare pe harta oficială și este prea mic pentru o zonă este un punct de interes: 177 în total. Un punct de interes are o poziție, un nume, o categorie și zona în care se află. Nu are contur, nu este geofence și nu produce vizite.

| Categorie | Ce cuprinde | Câte |
| --- | --- | --- |
| `toilet` | Grupurile de toalete | 3 |
| `food` | Standurile din Food Corner, numerele 1–48 din legendă; cinci dintre ele apar în două locuri | 53 |
| `drink` | Cele 21 de baruri marcate doar cu pictograma de bar și cafenelele și barurile cu nume, numerele 49–56; 5 To Go apare în trei locuri | 31 |
| `shop` | Fashion Street (numerele roz 1–27), Magazin Lidl și Sex Shop by Love Beach | 29 |
| `activation` | Activările partenerilor, literele roz din legendă; Red Bull apare în trei locuri | 23 |
| `attraction` | Experiențele, terenurile de sport și locurile cu muzică ce nu sunt zone: roata panoramică, tiroliana, The Bus, Piațeta Nibiru și altele | 13 |
| `service` | Top-up (8), ATM (2), MAI (2), Locker - Fanbox (2), bilete, help desk, sistemul de garanție (2), zonele VIP și UVIP | 20 |
| `medical` | Spitalul, trei puncte mici cu aceeași pictogramă și caravana cu medici | 5 |

Lista categoriilor este închisă: un client poate alege pictograma după `category` fără o ramură „altceva”.

Unde se află: 96 pe promenadă (`zone_id: "perimetru"`), 57 în Food Corner, 7 în Arena, 5 în Muzeul Planetelor, 4 în The Fool, 3 în Berărie, câte 2 în Parcul de distracții și la Scena centrală și 1 în Space Theatre.

Secțiunea „Food Corner” din legendă nu este zona `food-corner`: legenda numește așa toate standurile de mâncare din complex. Din cele 53 de puncte ale secțiunii, 23 sunt în zona `food-corner`, 28 pe promenadă (cele mai multe pe bulevardul de nord), 1 în Berărie și 1 în The Fool. Zona `food-corner` mai cuprinde 23 dintre cele 27 de magazine de pe Fashion Street.

### Ce poate și ce nu poate spune GPS-ul despre un stand

- **Nu poate spune că un telefon a fost la un anumit stand.** Eroarea GPS este de 5–15 m și crește în mulțime, iar un stand are 3–6 m lățime. Pe Fashion Street standurile sunt la 5–6 m unul de altul; 125 din cele 177 de puncte au alt punct la mai puțin de 15 m, iar distanța mediană până la cel mai apropiat vecin este de 11 m. O cifră de tipul „vizitatori la standul X” sau „timp petrecut la standul X”, scoasă din GPS, ar fi inventată.
- **Poate spune în ce zonă este standul.** `zone_id` leagă punctul de zona lui, iar cifrele zonei (vizite, timp petrecut, ocupare) sunt adevărate pentru toate punctele din ea, la comun. Cele 57 de puncte din Food Corner împart cifrele Food Corner.
- **Poate da un trafic în apropiere, pe grupuri.** Pentru un punct izolat sau pentru un grup de puncte, backend-ul poate număra telefoanele cu poziții într-o rază de cel puțin 25–30 m. Este un indicator de trecere, nu de vizită, și se raportează pe tot grupul din rază. Exemplu: Red Bull de pe bulevardul de est (`partener-red-bull-3`) are un bar la 12 m și următoarea activare, Ursus Remix, la 28 m; Red Bull din zona de activări (`partener-red-bull`) are Sprite la 18 m, deci acolo cifra corectă este a întregului grup de activări.
- **Pentru cifre pe stand este nevoie de altă sursă:** un senzor de prezență la stand, plățile sau scanările de acolo. Nu fac parte din acest demo.

### Formatul în sursă

În `demo-map.toml`, câte un tabel `[[pois]]` pentru fiecare punct:

```toml
[[pois]]
id = "partener-red-bull"
name = "Red Bull"
category = "activation"
brand = "Red Bull"
legend = "U"
legend_section = "Parteneri"
position = [150.7, 350.8]
```

| Câmp | Obligatoriu | Ce este |
| --- | --- | --- |
| `id` | da | Litere mici fără diacritice, cifre și cratime; unic în toată harta, nu doar între puncte |
| `name` | da | Numele din legenda hărții oficiale |
| `category` | da | Una dintre cele opt categorii de mai sus |
| `position` | da | `[x, y]` în metri, în sistemul local al hărții |
| `brand` | nu | Marca partenerului: la activări și la locurile „by” un partener |
| `legend` | nu | Semnul de pe harta oficială: un număr sau o literă. Facilitățile au doar pictogramă, deci nu au semn |
| `legend_section` | nu | Secțiunea din legendă: `Food Corner`, `Cafenea / Bar`, `Fashion Street`, `Parteneri`, `Experiențe`, `Sport`, `Music Spot`, `Facilități`. Același semn apare în mai multe secțiuni (există și standul 1 din Food Corner, și magazinul 1 de pe Fashion Street) |
| `footprint_m` | nu | `[lățime, adâncime]` în metri, aproximativ, unde clădirea se vede pe harta oficială |

`zone_id` nu se scrie în sursă: se calculează din poziție la generare și apare doar în GeoJSON. Un loc care apare de mai multe ori pe harta oficială are câte un punct pentru fiecare apariție, cu id-uri numerotate: `partener-red-bull`, `partener-red-bull-2`, `partener-red-bull-3`.

### Cum le poate folosi fiecare componentă

| Componentă | Ce poate face cu punctele de interes |
| --- | --- |
| Aplicația iOS | Le arată pe ecranul cu harta, cu pictograma după `category`; caută și filtrează („toalete”, „mâncare”, o marcă); arată cea mai apropiată toaletă față de poziția curentă și standurile din zona în care este telefonul. Nu creează geofence-uri pentru ele și nu trimite evenimente despre ele |
| Backend | Le încarcă din GeoJSON și le servește; leagă cifrele unei zone de punctele din ea prin `zone_id`; poate calcula traficul în apropiere pe grupuri de puncte, ca agregat și cu regula de ascundere sub 10 persoane |
| Panoul web | Un strat de puncte peste hartă, cu filtru pe categorie și pe marcă; la clic pe o zonă, lista punctelor din ea; pentru un partener, cifrele zonei în care are activarea |
| MCP | Răspunde la „unde este standul Red Bull?” sau „ce standuri sunt în Food Corner?” |
| Simulatorul | Deocamdată nu le folosește: telefoanele virtuale merg spre zone. Mai târziu pot deveni opriri pe drum |

Starea la 12 decembrie 2026: punctele de interes există doar în fișierele din acest director. `GET /v1/events/{event_id}/zones` întoarce numai elementele `perimeter` și `zone`, deci aplicația și panoul nu le primesc încă; este nevoie de o schimbare în `contracts/`, descrisă în `simulator/PROGRES.md`.

### Ce nu este pe hartă și ce a fost ajustat

- Semnele roz „I” și „W” de lângă Muzeul Planetelor nu au nicio intrare în legenda Parteneri. Nu au fost puse pe hartă.
- „Check-in” apare în legendă, dar pictograma lui nu apare nicăieri în complex.
- Barul de lângă heliport, parcarea, stația de autobuz și campingul sunt în afara perimetrului.
- A doua tiroliană, de la Scena centrală spre Magazin Lidl, nu are semn în legendă.
- Locațiile A–G și I din legendă sunt deja zone; nu apar și ca puncte.
- Pizza Mafia este în legendă și la Food Corner, și la Music Spot, cu același număr 17. Pe hartă sunt două semne „17”, lângă Berărie și sub terenurile de padel; amândouă sunt trecute ca standuri de mâncare, pentru că nu se poate spune care este locul cu muzică.
- Trei puncte mici poartă pictograma „Spital” din legendă și se numesc tot „Spital”; spitalul propriu-zis este `spital`, clădirea de 39 × 49 m din vest.
- Numele sunt scrise ca în legendă, inclusiv „Burgr Factory”, „Plescavita” și „Dominos”. Miniso apare de două ori în legendă, la 21 și la 27.
- Poziția este centrul semnului de pe harta oficială, citit cu o abatere de 1–2 m. La clădirile mari (toaletele din vest și din nord, spitalul, Magazin Lidl, Lidl, zonele VIP) este centrul clădirii, iar cele două baruri ale Berăriei stau pe clădirile lor, la 5–6 m de pictogramă, în zonă. Trei standuri al căror semn cade la mai puțin de 1 m de marginea unei zone au fost mutate cu cel mult 2 m, ca apartenența să fie clară: Vafe Obraznice și Gold Baklava spre interiorul Food Corner, Galactic Popcorn în afara Parcului de distracții.
- La Balci, Sex Shop by Love Beach și două baruri cad în conturul The Fool, care este zonă cu bilet, deși pe harta oficială par să fie în fața sălii: conturul zonei este mai larg decât clădirea. Zona nu a fost schimbată.

### Lista completă

Semnul este cel din legenda hărții oficiale. Ordinea este cea din `demo-map.toml`.

**Facilități** (50)

| Semn | Nume | Id | Categorie | Marcă | Zonă |
| --- | --- | --- | --- | --- | --- |
| – | Toaletă | `toaleta-vest` | `toilet` | – | `perimetru` |
| – | Toaletă | `toaleta-nord` | `toilet` | – | `perimetru` |
| – | Toaletă | `toaleta-arena` | `toilet` | – | `arena` |
| – | Bar | `bar-01` | `drink` | – | `beraria` |
| – | Bar | `bar-02` | `drink` | – | `beraria` |
| – | Bar | `bar-03` | `drink` | – | `parc-distractii` |
| – | Bar | `bar-04` | `drink` | – | `parc-distractii` |
| – | Bar | `bar-05` | `drink` | – | `muzeul-planetelor` |
| – | Bar | `bar-06` | `drink` | – | `perimetru` |
| – | Bar | `bar-07` | `drink` | – | `perimetru` |
| – | Bar | `bar-08` | `drink` | – | `perimetru` |
| – | Bar | `bar-09` | `drink` | – | `perimetru` |
| – | Bar | `bar-10` | `drink` | – | `arena` |
| – | Bar | `bar-11` | `drink` | – | `arena` |
| – | Bar | `bar-12` | `drink` | – | `arena` |
| – | Bar | `bar-13` | `drink` | – | `food-corner` |
| – | Bar | `bar-14` | `drink` | – | `sala-comedie` |
| – | Bar | `bar-15` | `drink` | – | `food-corner` |
| – | Bar | `bar-16` | `drink` | – | `scena-centrala` |
| – | Bar | `bar-17` | `drink` | – | `sala-comedie` |
| – | Bar | `bar-18` | `drink` | – | `perimetru` |
| – | Bar | `bar-19` | `drink` | – | `perimetru` |
| – | Bar | `bar-20` | `drink` | – | `perimetru` |
| – | Bar | `bar-21` | `drink` | – | `perimetru` |
| – | Top-up | `topup-vest` | `service` | – | `perimetru` |
| – | Top-up | `topup-nord` | `service` | – | `perimetru` |
| – | Top-up | `topup-gradini` | `service` | – | `perimetru` |
| – | Top-up | `topup-est-1` | `service` | – | `perimetru` |
| – | Top-up | `topup-est-2` | `service` | – | `perimetru` |
| – | Top-up | `topup-est-3` | `service` | – | `perimetru` |
| – | Top-up | `topup-est-4` | `service` | – | `perimetru` |
| – | Top-up | `topup-est-5` | `service` | – | `perimetru` |
| – | ATM | `atm-vest` | `service` | – | `perimetru` |
| – | ATM | `atm-est` | `service` | – | `perimetru` |
| – | MAI | `mai-vest` | `service` | – | `perimetru` |
| – | MAI | `mai-est` | `service` | – | `perimetru` |
| – | Locker - Fanbox | `locker-vest` | `service` | – | `perimetru` |
| – | Locker - Fanbox | `locker-est` | `service` | – | `perimetru` |
| – | Bilete | `bilete-est` | `service` | – | `perimetru` |
| – | Help Desk | `help-desk` | `service` | – | `perimetru` |
| – | Sistem de garanție | `garantie-1` | `service` | – | `perimetru` |
| – | Sistem de garanție | `garantie-2` | `service` | – | `perimetru` |
| – | Zonă VIP | `zona-vip` | `service` | – | `arena` |
| – | Zonă UVIP | `zona-uvip` | `service` | – | `arena` |
| – | Sex Shop by Love Beach | `sex-shop` | `shop` | Love Beach | `sala-comedie` |
| – | Spital | `spital` | `medical` | – | `perimetru` |
| – | Spital | `spital-scena-centrala` | `medical` | – | `scena-centrala` |
| – | Spital | `spital-gradini` | `medical` | – | `perimetru` |
| – | Spital | `spital-est` | `medical` | – | `perimetru` |
| – | Caravana cu medici | `caravana-medici` | `medical` | – | `perimetru` |

**Food Corner** (53)

| Semn | Nume | Id | Categorie | Marcă | Zonă |
| --- | --- | --- | --- | --- | --- |
| 1 | American Ice Cream | `mancare-american-ice-cream` | `food` | – | `perimetru` |
| 1 | American Ice Cream | `mancare-american-ice-cream-2` | `food` | – | `food-corner` |
| 2 | Eat Here Donuts | `mancare-eat-here-donuts` | `food` | – | `perimetru` |
| 2 | Eat Here Donuts | `mancare-eat-here-donuts-2` | `food` | – | `perimetru` |
| 3 | Famous Waffles | `mancare-famous-waffles` | `food` | – | `perimetru` |
| 3 | Famous Waffles | `mancare-famous-waffles-2` | `food` | – | `food-corner` |
| 4 | Pizza Vibe | `mancare-pizza-vibe` | `food` | – | `perimetru` |
| 5 | Nikos Greek Taverna | `mancare-nikos-greek-taverna` | `food` | – | `perimetru` |
| 6 | Burgr Factory | `mancare-burgr-factory` | `food` | – | `perimetru` |
| 7 | August Rumenit | `mancare-august-rumenit` | `food` | – | `perimetru` |
| 8 | Splendid Chicken | `mancare-splendid-chicken` | `food` | – | `perimetru` |
| 9 | Cartofisserie | `mancare-cartofisserie` | `food` | – | `perimetru` |
| 9 | Cartofisserie | `mancare-cartofisserie-2` | `food` | – | `perimetru` |
| 10 | La Mici | `mancare-la-mici` | `food` | – | `perimetru` |
| 11 | Treevi & Bao House | `mancare-treevi-bao-house` | `food` | – | `perimetru` |
| 12 | The Food Story | `mancare-the-food-story` | `food` | – | `perimetru` |
| 13 | Sea You Noodles | `mancare-sea-you-noodles` | `food` | – | `perimetru` |
| 14 | Dominos | `mancare-dominos` | `food` | – | `perimetru` |
| 15 | Trenta Pizza | `mancare-trenta-pizza` | `food` | – | `perimetru` |
| 16 | Shaormeria Băneasa | `mancare-shaormeria-baneasa` | `food` | – | `perimetru` |
| 17 | Pizza Mafia | `mancare-pizza-mafia` | `food` | – | `beraria` |
| 17 | Pizza Mafia | `mancare-pizza-mafia-2` | `food` | – | `perimetru` |
| 18 | Burgerini | `mancare-burgerini` | `food` | – | `food-corner` |
| 19 | Dabo | `mancare-dabo` | `food` | – | `food-corner` |
| 20 | KFC | `mancare-kfc` | `food` | – | `food-corner` |
| 21 | Taco Bell | `mancare-taco-bell` | `food` | – | `food-corner` |
| 22 | Cannoleria | `mancare-cannoleria` | `food` | – | `food-corner` |
| 23 | Macaroni | `mancare-macaroni` | `food` | – | `food-corner` |
| 24 | Reina | `mancare-reina` | `food` | – | `food-corner` |
| 25 | Bulevard Doner | `mancare-bulevard-doner` | `food` | – | `food-corner` |
| 26 | Texas BBQ | `mancare-texas-bbq` | `food` | – | `food-corner` |
| 27 | Meat Inc | `mancare-meat-inc` | `food` | – | `food-corner` |
| 28 | Panadrino | `mancare-panadrino` | `food` | – | `food-corner` |
| 29 | Vafe Obraznice | `mancare-vafe-obraznice` | `food` | – | `food-corner` |
| 30 | Pure Vibe | `mancare-pure-vibe` | `food` | – | `food-corner` |
| 31 | Pokka Churros | `mancare-pokka-churros` | `food` | – | `food-corner` |
| 32 | Buzz Over | `mancare-buzz-over` | `food` | – | `perimetru` |
| 33 | Ruby | `mancare-ruby` | `food` | – | `perimetru` |
| 34 | Kranz | `mancare-kranz` | `food` | – | `perimetru` |
| 35 | Lotto | `mancare-lotto` | `food` | – | `perimetru` |
| 36 | Dooz | `mancare-dooz` | `food` | – | `perimetru` |
| 37 | Vitium Burgers | `mancare-vitium-burgers` | `food` | – | `perimetru` |
| 38 | Boutique Sweet | `mancare-boutique-sweet` | `food` | – | `perimetru` |
| 39 | La Balci | `mancare-la-balci` | `food` | – | `sala-comedie` |
| 40 | Galactic Popcorn | `mancare-galactic-popcorn` | `food` | – | `perimetru` |
| 41 | Japanos | `mancare-japanos` | `food` | – | `food-corner` |
| 42 | Gold Baklava | `mancare-gold-baklava` | `food` | – | `food-corner` |
| 43 | Sombrero | `mancare-sombrero` | `food` | – | `food-corner` |
| 44 | Ikaria | `mancare-ikaria` | `food` | – | `food-corner` |
| 45 | Le Jambon | `mancare-le-jambon` | `food` | – | `food-corner` |
| 46 | Transalpina | `mancare-transalpina` | `food` | – | `food-corner` |
| 47 | Krust | `mancare-krust` | `food` | – | `food-corner` |
| 48 | Plescavita | `mancare-plescavita` | `food` | – | `perimetru` |

**Cafenea / Bar** (10)

| Semn | Nume | Id | Categorie | Marcă | Zonă |
| --- | --- | --- | --- | --- | --- |
| 49 | 5 To Go | `cafenea-5-to-go` | `drink` | – | `perimetru` |
| 49 | 5 To Go | `cafenea-5-to-go-2` | `drink` | – | `food-corner` |
| 49 | 5 To Go | `cafenea-5-to-go-3` | `drink` | – | `food-corner` |
| 50 | Pick Up Coffee | `cafenea-pick-up-coffee` | `drink` | – | `perimetru` |
| 51 | Tanz | `cafenea-tanz` | `drink` | – | `food-corner` |
| 52 | KAF | `cafenea-kaf` | `drink` | – | `perimetru` |
| 53 | Daiana Dines | `cafenea-daiana-dines` | `drink` | – | `food-corner` |
| 54 | Book Zone + Cafenea | `cafenea-book-zone-cafenea` | `drink` | – | `perimetru` |
| 55 | Domeniile Ostrov | `cafenea-domeniile-ostrov` | `drink` | – | `food-corner` |
| 56 | Altos Bar | `cafenea-altos-bar` | `drink` | – | `food-corner` |

**Fashion Street** (27)

| Semn | Nume | Id | Categorie | Marcă | Zonă |
| --- | --- | --- | --- | --- | --- |
| 1 | Porc | `fashion-porc` | `shop` | – | `perimetru` |
| 2 | Bogas | `fashion-bogas` | `shop` | – | `perimetru` |
| 3 | Neovista | `fashion-neovista` | `shop` | – | `food-corner` |
| 4 | Made by Society | `fashion-made-by-society` | `shop` | – | `perimetru` |
| 5 | Noriel | `fashion-noriel` | `shop` | – | `perimetru` |
| 6 | Young Rich White | `fashion-young-rich-white` | `shop` | – | `food-corner` |
| 7 | Ice Concept | `fashion-ice-concept` | `shop` | – | `food-corner` |
| 8 | Eau Dubai | `fashion-eau-dubai` | `shop` | – | `food-corner` |
| 9 | Flash Art | `fashion-flash-art` | `shop` | – | `food-corner` |
| 10 | Secret Fashion Society | `fashion-secret-fashion-society` | `shop` | – | `food-corner` |
| 11 | Signature by G | `fashion-signature-by-g` | `shop` | – | `food-corner` |
| 12 | Modish | `fashion-modish` | `shop` | – | `food-corner` |
| 13 | Lainer | `fashion-lainer` | `shop` | – | `food-corner` |
| 14 | FDA | `fashion-fda` | `shop` | – | `food-corner` |
| 15 | Party Shop | `fashion-party-shop` | `shop` | – | `food-corner` |
| 16 | Urban Brands | `fashion-urban-brands` | `shop` | – | `food-corner` |
| 17 | Maws Shop | `fashion-maws-shop` | `shop` | – | `food-corner` |
| 18 | Waves | `fashion-waves` | `shop` | – | `food-corner` |
| 19 | Girl Code | `fashion-girl-code` | `shop` | – | `food-corner` |
| 20 | Hamza | `fashion-hamza` | `shop` | – | `food-corner` |
| 21 | Miniso | `fashion-miniso` | `shop` | – | `food-corner` |
| 22 | Dahlia | `fashion-dahlia` | `shop` | – | `food-corner` |
| 23 | Art Area | `fashion-art-area` | `shop` | – | `food-corner` |
| 24 | Southside | `fashion-southside` | `shop` | – | `food-corner` |
| 25 | Barner | `fashion-barner` | `shop` | – | `food-corner` |
| 26 | Grim | `fashion-grim` | `shop` | – | `food-corner` |
| 27 | Miniso | `fashion-miniso-2` | `shop` | – | `food-corner` |

**Parteneri** (24)

| Semn | Nume | Id | Categorie | Marcă | Zonă |
| --- | --- | --- | --- | --- | --- |
| A | Ursus Cooler | `partener-ursus-cooler` | `activation` | Ursus | `perimetru` |
| B | Ursus Sports Bar | `partener-ursus-sports-bar` | `activation` | Ursus | `perimetru` |
| C | Ursus Remix | `partener-ursus-remix` | `activation` | Ursus | `perimetru` |
| D | Lidl | `partener-lidl` | `activation` | Lidl | `muzeul-planetelor` |
| E | Magazin Lidl | `partener-magazin-lidl` | `shop` | Lidl | `perimetru` |
| F | Coca Cola | `partener-coca-cola` | `activation` | Coca-Cola | `perimetru` |
| G | Glo Hilo Join the Circle | `partener-glo-hilo-join-the-circle` | `activation` | glo | `arena` |
| H | BT | `partener-bt` | `activation` | BT | `muzeul-planetelor` |
| J | eMAG | `partener-emag` | `activation` | eMAG | `perimetru` |
| K | Essence | `partener-essence` | `activation` | Essence | `perimetru` |
| L | Sprite | `partener-sprite` | `activation` | Sprite | `perimetru` |
| M | Bump App | `partener-bump-app` | `activation` | Bump | `perimetru` |
| N | Takis | `partener-takis` | `activation` | Takis | `perimetru` |
| O | Bumbu | `partener-bumbu` | `activation` | Bumbu | `perimetru` |
| P | Oppo | `partener-oppo` | `activation` | Oppo | `perimetru` |
| Q | Velo | `partener-velo` | `activation` | Velo | `perimetru` |
| R | Head & Shoulders + Old Spice | `partener-head-shoulders-old-spice` | `activation` | Head & Shoulders, Old Spice | `perimetru` |
| S | Jagermeister | `partener-jagermeister` | `activation` | Jägermeister | `perimetru` |
| T | Stay Fit | `partener-stay-fit` | `activation` | Stay Fit | `perimetru` |
| U | Red Bull | `partener-red-bull` | `activation` | Red Bull | `perimetru` |
| U | Red Bull | `partener-red-bull-2` | `activation` | Red Bull | `perimetru` |
| U | Red Bull | `partener-red-bull-3` | `activation` | Red Bull | `perimetru` |
| V | Kent | `partener-kent` | `activation` | Kent | `perimetru` |
| Y | Promotors | `partener-promotors` | `activation` | Promotors | `food-corner` |

**Experiențe** (6)

| Semn | Nume | Id | Categorie | Marcă | Zonă |
| --- | --- | --- | --- | --- | --- |
| H | Roata panoramică | `roata-panoramica` | `attraction` | – | `perimetru` |
| J | Tiroliana Lidl | `tiroliana-lidl` | `attraction` | Lidl | `perimetru` |
| K | Internet Cafe: Aryo Gaming / No Name Lounge | `internet-cafe` | `attraction` | – | `perimetru` |
| L | Expo Reptile | `expo-reptile` | `attraction` | – | `muzeul-planetelor` |
| M | Soundwaves Tattoo | `soundwaves-tattoo` | `attraction` | – | `perimetru` |
| N | Codițe afro by Nazra | `codite-afro` | `attraction` | Nazra | `food-corner` |

**Sport** (3)

| Semn | Nume | Id | Categorie | Marcă | Zonă |
| --- | --- | --- | --- | --- | --- |
| O | Teren de basket by BT | `teren-basket` | `attraction` | BT | `perimetru` |
| P | Terenuri de padel by Lidl | `terenuri-padel` | `attraction` | Lidl | `perimetru` |
| Q | Roller Rink by Energy Games | `roller-rink` | `attraction` | Energy Games | `perimetru` |

**Music Spot** (4)

| Semn | Nume | Id | Categorie | Marcă | Zonă |
| --- | --- | --- | --- | --- | --- |
| R | Eclipse Music Spot | `eclipse-music-spot` | `attraction` | – | `food-corner` |
| S | Domeniile Mitroi | `domeniile-mitroi` | `attraction` | – | `perimetru` |
| T | The Bus | `the-bus` | `attraction` | – | `muzeul-planetelor` |
| V | Piațeta Nibiru | `piateta-nibiru` | `attraction` | – | `space-theatre` |

## Cine folosește harta și cum

Harta este doar date comune: forme, id-uri, nume, bilet sau acces liber, capacitate. Fiecare componentă își construiește peste ea propria logică și propriul aspect; nimic din acestea nu stă în fișier.

| Componentă | De unde ia harta | Logica ei | Aspectul ei |
| --- | --- | --- | --- |
| Aplicația iOS | Zonele și perimetrul, de la backend (`GET /v1/events/{event_id}/zones`) | Află în ce zonă este telefonul și aplică regulile de vizită: 2 minute pentru confirmare, două puncte în afară pentru ieșire | Își desenează singură ecranul cu harta, în tema aplicației |
| Backend | Încarcă fișierul și servește zonele și senzorii prin API | Transformă evenimentele în vizite, ocupare și timp petrecut pe zonă | Nu are |
| Panoul web | Zonele și perimetrul, de la backend | Colorează zonele după ocupare, arată punctele care se mișcă, filtrează după zonă | Desenează harta în stilul panoului |
| Simulatorul | Citește fișierul direct | Plimbă telefoanele virtuale pe alei și pune senzorii virtuali la porți | Nu are |

De reținut:

- **Aspectul nu este în hartă.** Fișierul nu are culori, simboluri sau stiluri. `demo-map.svg` este doar un desen de verificare, nu interfața cuiva.
- **Aleile nu trec prin API**, conform `contracts/README.md`. Le folosește simulatorul; panoul le desenează ca fundal, citite direct din fișier.
- **O singură logică se repetă: în ce zonă cade un punct.** O au aplicația (`LocationCore`), simulatorul (`DemoMap.zone_at`) și, eventual, backend-ul, iar răspunsurile trebuie să coincidă. Harta ajută prin faptul că zonele nu se suprapun, dar un punct aflat exact pe o margine poate fi judecat diferit. Planul complet scapă de repetare rulând în simulator codul de localizare al aplicației; la semifinală sunt implementări separate.

Starea la 12 decembrie 2026: aplicația iOS desenează încă zone de probă scrise în cod, după prima schemă a hărții, și trebuie trecută pe zonele din API. Backend-ul servește zonele prin API, iar panoul citește deocamdată fișierul direct. Punctele de interes au propria secțiune, mai sus.

## Formatul GeoJSON

Un singur `FeatureCollection`, cu coordonate `[lon, lat]`. Fiecare element are `properties.kind` și `properties.id`. Id-urile sunt unice în cadrul unui `kind`: o poartă apare și ca `gate`, și ca `path_node`, cu același id. Id-ul unui punct de interes este unic în toată harta.

| `kind` | Geometrie | Proprietăți |
| --- | --- | --- |
| `perimeter` | Polygon | `name`, `area_m2`, `monitor_circle` (`center`, `radius_m`): cercul care cuprinde perimetrul, pentru geofence-urile circulare din iOS |
| `zone` | Polygon | `name`, `zone_type` (`stage`, `bar`, `stand`, `attraction`), `requires_ticket`, `capacity`, `area_m2`, opțional `stage_name` |
| `gate` | Point | `name`, `radius_m`, `zone_id`: unde intri prin poartă, adică o zonă sau, pentru intrările în complex, perimetrul (`perimetru`) |
| `sensor` | Point | `name`, `gate_id`, `virtual` |
| `path_node` | Point | `node_kind` (`gate`, `junction`, `entry`), opțional `zone_id` |
| `path` | LineString | `from`, `to` (id-uri de noduri), `path_type` (`promenade` = alee principală, `alley` = alee scurtă spre o zonă), `width_m`, `length_m` |
| `poi` | Point | `name`, `category` (`toilet`, `food`, `drink`, `shop`, `activation`, `attraction`, `service`, `medical`), `zone_id`: zona care îl conține sau perimetrul (`perimetru`); opțional `brand`, `legend`, `legend_section`, `footprint_m` (`[lățime, adâncime]`) |

Membrul `festflow` de la rădăcină ține `map_id`, `map_name`, `version`, `simulated: true`, `size_m` și ancora. Cu ancora, orice client poate trece înapoi în metri; în Python: `festflow_sim.demo_map.from_geojson`, din `simulator/`.

Zonele nu se suprapun: un punct cade în cel mult o zonă. Aleile trec printre zone și ating doar marginea zonei în care duc. Elementele `poi` sunt ultimele din fișier; un client care citește doar `perimeter` și `zone` nu este afectat de ele.

## Mutarea hărții

Ancora din `[anchor]` leagă un punct al hărții (accesul Vest) de locul lui real de pe glob, iar `bearing_deg = 20` rotește harta ca pe teren. Pentru un loc deschis de lângă hackathon se schimbă `lat`, `lon` și `bearing_deg`, apoi se regenerează harta (vezi mai jos). Testul din `simulator/` care verifică așezarea peste Nibiru trebuie actualizat odată cu ancora.

## Reguli verificate

`map build` refuză să scrie o hartă care încalcă o regulă, iar testele din `simulator/` verifică același lucru:

- fiecare zonă are cel puțin 40 m lățime (pragul de 30–40 m cerut de GPS);
- zonele nu se suprapun și stau la cel puțin 8 m una de alta;
- zonele stau în perimetru, la cel puțin 10 m de el;
- fiecare zonă are cel puțin o intrare legată de alei, graful de alei este conex și cel puțin o poartă stă pe perimetru;
- aleile nu trec prin alte zone; porțile stau pe marginea zonei lor; fiecare senzor stă în raza porții lui;
- fiecare punct de interes are un id unic în toată harta și o categorie cunoscută, stă în perimetru și la cel puțin 1 m de marginea oricărei zone, iar `zone_id` corespunde poziției lui;
- două puncte de interes stau la cel puțin 2 m unul de altul;
- toaletele și standurile (`toilet`, `food`, `drink`, `shop`, `activation`) stau la cel mult 40 m de o alee sau de o zonă.

## Cum se schimbă harta

Se editează doar `demo-map.toml`, apoi se regenerează celelalte două fișiere cu unealta din `simulator/`:

```bash
cd simulator
uv run festflow-sim map build    # validează sursa și rescrie demo-map.geojson și demo-map.svg
uv run festflow-sim map check    # verifică regulile și dacă fișierele generate sunt la zi
uv run pytest                    # testele hărții
```

Un punct de interes nou este un tabel `[[pois]]` nou la sfârșitul sursei; rândul lui se adaugă și în lista de mai sus, iar un test verifică dacă lista corespunde hărții. O schimbare de id, de tip de zonă sau de proprietate atinge și contractele din `contracts/`, care citează id-urile de aici. Jurnalul schimbărilor și alegerile făcute sunt în `simulator/PROGRES.md`.

În Docker, simulatorul și backend-ul nu văd rădăcina repo-ului: directorul `map/` trebuie copiat sau montat în imagine. Simulatorul îl caută la calea din variabila `FESTFLOW_MAP_DIR`.
