# Statistici și predicții pentru viitor

Din aceleași evenimente brute se pot scoate mult mai multe decât cei șase indicatori de bază. Statisticile descriptive sunt posibile după un singur eveniment; predicțiile utile cer cel puțin un sezon de date reale.

## Statistici noi

| Statistică | La ce răspunde | Posibilă după |
| --- | --- | --- |
| Fluxuri între zone | De unde vin oamenii la barul X și unde pleacă după | Un eveniment |
| Reținere pe artist | Ce parte din public rămâne după fiecare concert | Un eveniment |
| Punctualitate față de artistul favorit | Cu cât timp înainte ajung fanii unui artist | Un eveniment |
| Preferințe declarate vs. comportament | Câți dintre cei care au ales artistul au fost efectiv la scenă | Un eveniment |
| Timp la porți | Cât durează trecerea prin zona de intrare, ca estimare a cozii | Un eveniment |
| Captare pe promenadă | Câți dintre cei care trec pe lângă o atracție se și opresc | Câteva zile de promenadă |
| Conversie promenadă → bilet | Câți vizitatori de promenadă ajung să înregistreze un bilet | Un sezon |
| Vizitatori care revin | De câte ori revine același cont într-un sezon | Un sezon |
| Segmente de public | Tipare de comportament: „vine devreme”, „doar headliner”, „promenadă seara” | Un sezon |

## Predicții

| Predicție | La ce folosește | Date în plus |
| --- | --- | --- |
| Ocupare pe zonă în următoarele 30–120 de minute | Mutarea personalului înainte de aglomerație | Programul și sosirile aflate pe drum |
| Ora de golire | Până când păstrăm personal noaptea | Istoricul serilor cu artiști similari |
| Sosiri pe intervale în ziua evenimentului | Dimensionarea porților și a parcării | Vreme, trafic, ziua săptămânii |
| Audiență pe artist | Alegerea scenei și a orei | Preferințe declarate, calibrate cu prezența reală |
| Necesar de personal pe zonă și tură | Planificarea turelor cu zile înainte | Prognoza de ocupare |
| Risc de aglomerare | Alertă înainte ca o zonă să depășească densitatea sigură | Capacitatea zonelor |
| Rata de neprezentare | Câți din cei cu bilet nu vin | Vânzări de bilete |
| Prezență pe promenadă în zilele fără festival | Program și personal în zilele obișnuite | Vreme, vacanțe, programul scenei centrale |
| Cerere la baruri și mâncare | Stocuri și personal la puncte de vânzare | Date de vânzări de la casele de marcat |
| Scenarii „ce-ar fi dacă” | Efectul mutării unui artist pe altă oră sau scenă | Simulatorul calibrat pe date reale |

## Cum le construim fără să promitem prea mult

1. Fiecare predicție pornește de la o bază simplă: media istorică pe oră și zi a săptămânii, corectată cu ce se vede în ziua respectivă.
2. Fiecare predicție se compară automat cu realitatea, iar eroarea ei apare în rapoarte. Biletele scanate rămân reperul.
3. Un model mai complex înlocuiește baza doar dacă o bate măsurabil pe date pe care nu le-a văzut.
4. Panourile și uneltele MCP afișează mereu un interval, nu o singură cifră.

În demo, predicțiile rulează pe date simulate. Asta dovedește că fluxul funcționează, nu că cifrele sunt corecte, iar în pitch merită spus deschis.

Segmentele de public și probabilitatea de revenire înseamnă profilare în sensul GDPR. Rămân la nivel de grup, cer un acord separat și intră în evaluarea de impact.
