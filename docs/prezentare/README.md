# Prezentarea proiectului

`FestFlow-prezentare.pdf` este prezentarea de 17 pagini a proiectului, cu accent pe agentul de operațiuni supravegheat de om: cum hotărăște, ce vede și ce apasă omul, cifrele serii agentului din simulator și ce este în `main` la 13 decembrie 2026.

Sursa este `index.html`, cu literele din `fonts/` și imaginile din `img/`. Culorile, razele și literele sunt cele din `design/tokens.json`, tema închisă: fundal plat, fără degradeuri și fără umbre.

Imaginile:

- `agent-*.png`: trei capturi ale secțiunii „Agent”, făcute pe serverul de probă din `web/e2e/server-de-proba.mts`;
- `drum.jpg` și `business-standuri.jpg`: capturi din panou, cu date simulate;
- `app-festivalul-tau.jpg` și `poveste-*.jpg`: capturi din aplicația de iPhone în tema unică, luate din `ios/capturi/` și micșorate la 660 px lățime.

PDF-ul se reface dintr-un browser: deschide `index.html` în Chrome și tipărește în PDF, cu pagina de 1280 × 720 px, fără margini și cu fundalurile pornite. Fără fereastră, din acest director:

```sh
"/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" --headless=new --no-pdf-header-footer \
  --allow-file-access-from-files --print-to-pdf=FestFlow-prezentare.pdf "file://$PWD/index.html"
```

Cifrele din pagina „Seara agentului” sunt cele din `simulator/README.md` (sămânța 12). Când se măsoară o seară întreagă cu agentul, se schimbă pagina 11 și lista „În lucru” de pe pagina 16.
