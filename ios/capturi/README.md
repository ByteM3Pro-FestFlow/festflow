# Capturi din aplicația iOS

Rezervă pentru prezentare, dacă aplicația nu poate fi arătată live, și dovada vizuală pentru tema unică. Făcute în Simulator, pe iPhone 18 Pro Max (1320 × 2868), la 12 decembrie 2026, cu bara de stare la 9:41. Vizitele sunt inventate, de aceea fiecare ecran cu cifre are eticheta „Date simulate”.

Capturile separate sunt în tema închisă. Tema deschisă apare în cele două planșe `…-tema-deschisa.png`.

| Fișier | Ce arată |
| --- | --- |
| `ecrane-pro-max.png` | Cele cinci file, alăturate, în tema închisă |
| `ecrane-tema-deschisa.png` | Cele cinci file, alăturate, în tema deschisă |
| `ecrane-secundare.png` | Pagina festivalului, cumpărarea, explicația localizării, harta cu o zonă aleasă și fila „Bilet” fără bilet, în tema închisă |
| `ecrane-secundare-tema-deschisa.png` | Aceleași cinci ecrane, în tema deschisă |
| `povestea-pro-max.png` | Cele nouă cadre ale poveștii, alăturate |
| `ecran-0` … `ecran-4` | Filele, câte una: festivalurile, biletul, programul, harta, „Festivalul tău” |
| `ecran-5` … `ecran-9` | Ecranele secundare, câte unul: pagina festivalului, cumpărarea, localizarea, zona aleasă, fila „Bilet” fără bilet |
| `poveste-1` … `poveste-9` | Cadrele poveștii, câte unul, în ordine |

## Ce lipsește și de ce

- **Harta colorată după aglomerație.** Nivelurile vin de la server; fără el, harta arată doar zonele.
- **Scanarea biletului.** Simulatorul nu are cameră.

## Cum se refac

Aplicația pornește direct pe un ecran cu argumentele de lansare din `ios/README.md`, secțiunea „Un ecran anume, pentru capturi”. Cadrul favoriților cere și `-FFFavourites`. Tema se schimbă cu `xcrun simctl ui <dispozitiv> appearance dark|light`, iar ora din bara de stare cu `xcrun simctl status_bar <dispozitiv> override --time 9:41`.
