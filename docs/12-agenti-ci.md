# Flux de lucru cu agenți și CI

Fiecare task trece prin aceeași buclă: implementare, verificare independentă, reparare dacă e cazul, verificare din nou, apoi CI și coada de merge. Ramura `main` rămâne verde tot timpul, iar agenții pot lucra în paralel și nesupravegheat fără să se calce.

**La hackathon, acum:** rulează varianta scurtă. Implementare cu teste, un singur verificator cu context curat, apoi merge imediat ce CI-ul existent este verde. Coada de merge, arbitrul și pipeline-ul de noapte nu există încă și nu se construiesc acum. Verificarea cifrelor nu se sare niciodată.

&#91;embedded content: bucla unui task · 4 pași, o decizie, o buclă de reparare\]

Un CI roșu trimite PR-ul tot la reparare, prin aceeași buclă.

## Rolurile din buclă

| Rol | Ce primește | Ce produce |
| --- | --- | --- |
| Planificator | Faza curentă și contractele | Taskuri mici, fiecare cu criterii de acceptare, lista de teste așteptate și fișierele pe care are voie să le atingă |
| Implementator | Un singur task, într-un worktree și o ramură proprii | Cod plus teste, un PR sub câteva sute de linii |
| Verificator | Doar diff-ul, criteriile de acceptare și rezultatele testelor, fără raționamentul implementatorului | Verdict: trece sau pică, cu o listă concretă de probleme |
| Al doilea verificator | PR-urile care ating localizarea, datele personale, autentificarea sau migrările | Un al doilea verdict independent, în locul aprobării umane |
| Reparator | Raportul verificatorului și logurile CI | Commit-uri de corecție pe același PR |
| Arbitru | Taskurile care au eșuat de trei ori, cu tot istoricul | Replanificare: sparge taskul, schimbă abordarea sau îl trece ca blocat în raportul zilnic |

Verificatorul este un agent separat, cu context curat, ca lucrarea să nu se noteze singură. Niciun PR nu așteaptă un om: după trei runde de reparare eșuate, taskul trece la arbitru. Agenții nu țin secrete și nu fac deploy direct; pe Mac mini ajunge doar ce a trecut prin coada de merge.

Planificatorul, arbitrul și al doilea verificator rulează pe Fable. Implementatorii și verificatorii de rutină rulează pe Opus 5.5, cu excepția taskurilor marcate complexe; regula și lista sunt în `docs/01-semifinala.md`, secțiunea „Taskuri și modele”.

## De ce nu se strică în paralel

- **Contract întâi.** Specificația OpenAPI și schema evenimentelor de locație stau în `contracts/`. Clienții Swift și TypeScript se generează din ele. O schimbare de contract este un PR separat, unul singur deschis la un moment dat.
- **Proprietate pe directoare.** Un task atinge un singur domeniu: `ios/`, `backend/` sau `web/`. Două taskuri paralele nu au voie să declare aceleași fișiere.
- **Resurse seriale.** Migrările de bază de date se fac pe rând; CI respinge două capete de migrare. Proiectul Xcode se generează dintr-un fișier de configurare, ca să nu apară conflicte în `.xcodeproj`.
- **Coadă de merge.** Fiecare PR este retestat peste starea curentă a lui `main` înainte de a intra. Două PR-uri verzi separat, dar incompatibile împreună, nu ajung amândouă în `main`.
- **Funcții ascunse.** Ce nu e gata stă în spatele unui feature flag, deci se poate integra zilnic fără să strice demo-ul.

## Pipeline-uri CI

| Pipeline | Rulează la | Ce verifică |
| --- | --- | --- |
| Contracte | Orice PR | Clienții generați sunt la zi; schimbările incompatibile în API sunt semnalate |
| Backend | PR-uri în `backend/` | Lint, tipuri, teste cu o bază PostgreSQL + PostGIS reală, migrările aplicate de la zero |
| Web | PR-uri în `web/` | Tipuri, lint, teste de componente, teste de browser pe fluxurile de staff și admin |
| iOS | PR-uri în `ios/` | Build, teste unitare, redarea traseelor GPX prin `LocationEngine`, pe runner macOS |
| Cap-coadă | La intrarea în coada de merge și noaptea | Pornește tot sistemul, rulează simulatorul cu un scenariu fix și compară agregatele cu valorile cunoscute |
| Securitate | Orice PR | Secrete scurse în cod, dependențe vulnerabile, commit-uri sau texte care atribuie munca unui agent AI |

Două seturi de teste „de aur” păzesc logica pe care agenții o pot strica fără să se vadă: trasee GPX înregistrate pe teren, cu vizitele așteptate pentru fiecare, și un eveniment simulat cu ocuparea și timpii petrecuți cunoscuți dinainte.

## Lucrul asincron

1. Taskurile stau într-o listă cu dependențe. Un agent preia doar un task ale cărui dependențe sunt deja în `main`.
2. Fiecare agent lucrează în worktree-ul lui și își lasă starea în PR: ce a făcut, ce a testat, ce a rămas.
3. Bucla implementare–verificare–reparare rulează singură până la verde sau până la limita de trei runde, când intervine arbitrul.
4. Toate PR-urile verzi intră singure în coada de merge. Cele din zonele sensibile au nevoie de două verdicte independente.
5. Noaptea, pipeline-ul cap-coadă rulează pe `main`. O regresie anulează automat commit-ul vinovat și deschide un task nou, cu logurile atașate.
6. Dimineața există un raport: ce a intrat, ce a fost anulat, ce e blocat. Îl citești când vrei; nimic nu te așteaptă.

Ce nu pot verifica agenții este GPS-ul real. Simulatorul acoperă logica, dar o plimbare cu telefonul prin câteva zone desenate rămâne singura dovadă că merge și pe teren. Traseul înregistrat intră apoi în setul de teste GPX.

Regula despre atribuirea muncii agenților AI este în `CLAUDE.md` din rădăcina repo-ului și se aplică tuturor agenților.
