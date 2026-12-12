# Etape de livrare

Acesta este planul complet, pentru finală și după; semifinala folosește varianta redusă din `docs/01-semifinala.md`. Opt faze, fiecare încheiată cu ceva ce se poate arăta. Faza 0 fixează contractele dintre componente; de acolo încolo, iOS, backend, web și simulatorul avansează în paralel în fiecare fază.

| Fază | Ce se construiește | Ce se poate arăta la final |
| --- | --- | --- |
| 0. Fundație | Monorepo, contractele, CI pe schelet, Docker Compose pe Mac mini, tunelul public, harta demo exportată ca GeoJSON | Pipeline verde pe toate componentele, harta demo în browser |
| 1. Conturi și conținut | Autentificare, evenimente, line-up, atracții; CRUD în admin; lista de atracții în aplicație | Adaugi o atracție în admin și apare în aplicație cu galerie |
| 2. Bilete și preferințe | Generare QR, scanare în aplicație, întrebările despre artiști și atracții | Fluxul complet al biletului, de la emitere la preferințe |
| 3. Localizare, offline și simulator | Editorul de zone, `LocationCore`, `LocationEngine`, coada locală, ingestia, simulatorul de flotă, telefonul marionetă | Un telefon virtual tras cu mouse-ul pe harta demo și două iPhone-uri reale pe trasee GPX |
| 4. Date live și MCP de citire | Vizite, agregate, panoul de staff, statisticile vizitatorului, uneltele MCP de citire | Ocuparea pe zone se schimbă live, iar Claude răspunde cu aceleași cifre |
| 5. Predicție | ETA pe praguri de distanță, prognoza pe artist, alerte, personal recomandat | Valul de sosiri apare în panou înainte să ajungă la porți |
| 6. Senzori | Serviciul-punte, ingestia de senzori, senzorii virtuali, senzorul real | Numărătoarea senzorului lângă estimarea din aplicație |
| 7. Repetiția de demo | Scenariul serii, rapoarte, uneltele MCP de acțiune, finisaje, varianta locală de rezervă | Demo-ul complet, cap-coadă, repetat de cel puțin două ori |

Faza 3 conține cel mai mare risc tehnic și este și miezul demo-ului. Dacă timpul până la hackathon e scurt, fazele 5 și 6 se pot reduce: predicția la varianta de bază și senzorii la un singur endpoint cu senzorul real.
