# Riscuri și întrebări deschise

Cele mai mari riscuri sunt adopția și precizia, nu codul.

| Risc | Efect | Ce facem |
| --- | --- | --- |
| Demo-ul depinde de internetul de la hackathon și de serverul de acasă | Panouri goale în fața juriului | Variantă locală pe laptop, repetată dinainte; înregistrare video de rezervă |
| GPS imprecis în mulțime și lângă structuri | Vizite atribuite zonei greșite | Zone mari, reguli de confirmare, eroare GPS simulată, un test pe teren real |
| Datele simulate par prea „curate” | Echipa Nibiru nu are încredere în cifre | Zgomot GPS, incidente de rețea în scenariu, etichetă vizibilă „date simulate” |
| Senzorul simplu nu distinge intrarea de ieșire | Ocuparea din senzori nu se poate calcula | Culoare separate sau doi senzori în serie; la demo, doar numărător de treceri |
| Agenții produc cod care trece testele, dar greșește logica | Cifre false în panouri | Testele de aur, doi verificatori pe zonele sensibile, revenire automată |
| Agenți fără aprobare umană | O schimbare proastă ajunge în `main` | Coada de merge, pipeline-ul de noapte, niciun secret și niciun deploy direct la agenți |
| Puțini vizitatori acceptă localizarea „Întotdeauna” (după demo) | Eșantion mic, cifre instabile | Scalare pe senzori și bilete scanate; marje de eroare afișate |
| Consum de baterie și App Review (după demo) | Dezinstalări, lansare întârziată | Cele trei trepte de localizare; funcții pentru vizitator bazate pe locație |

Întrebări la care am nevoie de răspunsul tău:

- [ ] Regulamentul hackathonului permite cod scris înainte de start?
- [ ] În ce repo lucrăm și cine pornește agenții?
- [ ] Unde ancorăm harta demo: pe coasta de lângă Costinești sau peste un loc deschis de lângă hackathon?

## Surse

- [Program și locații Nibiru](https://zilesinopti.ro/nibiru/), Zile și Nopți
- [GDPR Guide to National Implementation: Romania](https://www.whitecase.com/insight-our-thinking/gdpr-guide-national-implementation-romania), White & Case
- [Romania approves draft law creating stricter rules for protecting children online](https://cms.law/en/rou/legal-updates/romania-approves-draft-law-creating-stricter-rules-for-protecting-children-online), CMS
- [Guideline 5.1.1(ii): Write clear purpose strings](https://developer.apple.com/help/app-review/guideline-reference/5-1-1-purpose-strings), Apple App Review Help

* [The 2026-07-28 Specification](https://blog.modelcontextprotocol.io/posts/2026-07-28/), Model Context Protocol Blog
* [Changelog al specificației MCP](https://modelcontextprotocol.io/specification/latest/changelog), modelcontextprotocol.io

- [Cloudflare Tunnel: configurare și porturi](https://developers.cloudflare.com/tunnel/configuration), Cloudflare Docs

* [Beach, Please! 2025: programul pe zile](https://www.euronews.ro/articole/beach-please-2025-bilete-line-up-program-pe-zile-check-in-plata-reguli), Euronews România

- [Watermelon UI](https://ui.watermelon.sh/), biblioteca de componente React folosită ca inspirație
