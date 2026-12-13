# Prezentarea proiectului

`FestFlow-prezentare.pdf` este prezentarea de 17 pagini a proiectului, în ordinea pitch-ului: aglomerația care costă bani, FestFlow pe scurt (colectăm datele și le folosim), Demo 1 (seara simulată, analizată de Claude prin MCP și de agent, în timp real), apoi cum colectăm datele (aplicația plus senzorul de la porți) și funnel-ul vizitatorului de la bilet la ediția următoare (descoperă, cumpără, alege artiștii, pe drum, la poartă, în incintă, după), confidențialitatea și ce este în `main` la 13 decembrie 2026.

Sursa este `index.html`, cu literele din `fonts/` și imaginile din `img/`. Culorile, razele și literele sunt cele din `design/tokens.json`, tema închisă: fundal plat, fără degradeuri și fără umbre.

Imaginile:

- `agent-*.png`: trei capturi ale secțiunii „Agent”, făcute pe serverul de probă din `web/e2e/server-de-proba.mts`;
- `live.jpg`, `drum.jpg` și `business-standuri.jpg`: capturi din panou, cu date simulate;
- `bilet-*.jpg`, `app-festivalul-tau.jpg` și `poveste-*.jpg`: capturi din aplicația de iPhone în tema unică, luate din `ios/capturi/` și micșorate la 660 px lățime.

PDF-ul se reface dintr-un browser: deschide `index.html` în Chrome și tipărește în PDF, cu pagina de 1280 × 720 px, fără margini și cu fundalurile pornite. Fără fereastră, din acest director:

```sh
"/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" --headless=new --no-pdf-header-footer \
  --allow-file-access-from-files --print-to-pdf=FestFlow-prezentare.pdf "file://$PWD/index.html"
```

Cifrele din pagina „Ce aduce anticiparea” sunt cele din `simulator/README.md` (sămânța 12). Când se măsoară o seară întreagă cu agentul, se schimbă pagina 8 și lista „În lucru” de pe pagina 16.
