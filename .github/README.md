# CI

GitHub Actions rulează verificările fiecărui domeniu la orice PR (în orice ramură) și la orice push pe `main`, dar doar pe cele pe care schimbarea le poate strica. Un job roșu înseamnă că domeniul lui este stricat.

**Nimic nu blochează tehnic un merge cu CI roșu.** Pe planul gratuit, într-un depozit privat, GitHub nu oferă protecția ramurilor. Orchestratorii verifică singuri, cu `gh pr checks <număr>`, că toate joburile sunt verzi sau sărite înainte de integrare. Un job sărit (`skipped`) înseamnă că schimbarea nu atinge fișierele lui. Niciun job afișat nu înseamnă verde: un PR cu conflicte nu primește nicio rulare, iar un job `changes` roșu lasă restul sărite.

## Ce rulează

`workflows/ci.yml` pornește cu jobul `changes`, care decide ce joburi rulează, apoi rulează doar joburile alese:

| Job | Ce verifică | Local, din rădăcina repo-ului |
| --- | --- | --- |
| `contracts-map` | Contractele (scheme generate, exemple, Redocly, clientul TypeScript), copia hărții din backend, regulile hărții demo | `contracts/scripts/check.sh`<br>`map/copiaza-in-backend.sh --check`<br>`(cd simulator && uv run --locked festflow-sim map check)` |
| `backend` | `pytest` cu un PostgreSQL cu PostGIS real (aceeași imagine ca `backend/tests/conftest.py`) | `(cd backend && uv run --locked pytest)`: cere Docker pornit sau `TEST_POSTGRES_DSN` spre o bază goală, doar de test |
| `simulator` | Lint, format, teste (inclusiv seara de aur) | `cd simulator && uv run --locked ruff check . && uv run --locked ruff format --check . && uv run --locked pytest` |
| `web` | Lint, teste (pică și dacă nu rulează niciun test), build, clientul API generat la zi | `cd web && npm ci && npm run lint && npm test && npm run build`<br>`npm run api && git diff --exit-code -- src/lib/api/schema.d.ts` |
| `design` | Fișierele din `design/generated/` sunt la zi cu `tokens.json` | `node design/build.mjs --check` |
| `sensors` | Fiecare `sensors/tests/test_*.py`, rulat ca script, cu pachetele din `requirements.txt` | `cd sensors && rc=0; for t in tests/test_*.py; do python3 "$t" \|\| rc=1; done; exit $rc` |

Aplicația iOS nu are job: cere un runner macOS.

`--locked` face ca un `uv.lock` rămas în urmă față de `pyproject.toml` să pice, în loc să fie rezolvat din nou în tăcere. `uv` este fixat la o versiune, în `UV_VERSION` din `ci.yml`. `sensors/requirements.txt` nu fixează versiuni, așa că `ci.yml` le fixează printr-un fișier de constrângeri.

Pași informativi (`continue-on-error: true`), care pot fi roșii fără să pice jobul:

- `web`, „Clientul API generat este la zi”: pe `main`, `web/src/lib/api/schema.d.ts` a rămas în urmă față de `contracts/openapi.yaml`. Când echipa web îl regenerează (`npm run api`), se scoate `continue-on-error` din `ci.yml`.

### Ce joburi rulează pentru o schimbare

Regulile stau în `scripts/changed-areas.sh`, care se poate rula și local: `bash .github/scripts/changed-areas.sh origin/main...HEAD`. Un job rulează dacă se schimbă cel puțin un fișier din lista lui:

| Job | Fișierele care îl pornesc | De ce |
| --- | --- | --- |
| `contracts-map` | `contracts/`, `map/`, `backend/festflow/seed_data/`, `backend/festflow/mcp_tools.json`, `simulator/src/festflow_sim/demo_map/`, `simulator/src/festflow_sim/{cli.py,cli_paths.py,__init__.py}`, `simulator/{pyproject.toml,uv.lock}` | `check.sh` citește doar `contracts/`; `copiaza-in-backend.sh` compară `map/demo-map.geojson` cu copia din `backend/festflow/seed_data/`; `festflow-sim map check` citește `map/` și codul hărții din simulator |
| `backend` | `backend/`, `contracts/`, `map/`, `simulator/tests/golden/`, `ios/FestFlow/Resources/beach-please-2025.json` | Testele compară API-ul cu `contracts/`, harta și programul cu originalele lor și cifrele API-ului cu seara de aur a simulatorului |
| `simulator` | `simulator/`, `map/`, `design/`, `contracts/`, `backend/festflow/seed.py`, `backend/festflow/seed_data/` | Testele citesc harta, `design/generated/tokens.css`, schemele din contract și seed-ul backend-ului |
| `web` | `web/`, `contracts/`, `design/`, `map/` | Panoul importă harta, jetoanele de design și tipurile generate din contract |
| `design` | `design/` | `build.mjs --check` compară doar `design/generated/` cu `tokens.json` |
| `sensors` | `sensors/` | |
| toate | `.github/` | O schimbare de CI poate strica orice |

Pentru un PR, diferența este între baza lui și vârf (`bază...vârf`, adică doar ce s-a schimbat pe ramură). Pentru un push pe `main`, este între vechiul și noul vârf. Dacă vechiul vârf nu se cunoaște (ramură nouă, istorie rescrisă) sau diferența nu se poate calcula, rulează tot. Un PR doar cu documentație costă doar `changes` și `attribution`.

Cine adaugă o dependență nouă între domenii (un test care citește un fișier din alt director) o trece și în `changed-areas.sh` și în tabelul de mai sus, altfel jobul nu rulează când acel fișier se schimbă. Autotestul citește tabelul și pică dacă scriptul și tabelul nu spun același lucru.

Scriptul citește lista fișierelor cu `git diff --no-renames --name-only -z`: numele vin separate prin NUL, fără ghilimele, deci un nume cu diacritice, spații, `"` sau un rând nou se potrivește ca oricare altul. O mutare contează pentru ambele directoare, iar un tipar care nu se poate aplica pornește jobul lui.

### Autotestele scripturilor

Când se schimbă `.github/`, jobul `changes` rulează la sfârșit, cu copia din PR, cele două autoteste. Ele stau în `changes`, nu într-un job separat: un job nou ar costa încă un minut facturat, iar aici încap în minutul pe care `changes` îl plătește oricum. Dacă un autotest pică, `changes` e roșu și joburile domeniilor se sar; PR-ul trebuie reparat oricum.

```bash
bash .github/scripts/test-check-attribution.sh  # verificarea de atribuire
bash .github/scripts/test-changed-areas.sh      # alegerea joburilor, plus tabelul de mai sus
```

Fiecare construiește un depozit git de unică folosință într-un director temporar, afișează câte o linie pe caz și se termină cu `N trecute, M greșite`; iese cu 1 dacă un caz e greșit. Rulează și pe macOS (bash 3.2), și pe Linux.

`workflows/attribution.yml` are un singur job, `attribution`, descris mai jos.

Ambele fluxuri au doar drept de citire (`contents: read`), nu folosesc secrete și nu fac deploy. Un push nou într-un PR oprește rularea veche a aceluiași PR; pe `main` fiecare rulare are grupul ei, după numărul rulării, deci nu este oprită și nici scoasă din așteptare de una mai nouă.

## Regula de atribuire

`CLAUDE.md` cere ca agenții AI să nu apară niciodată drept contribuitori. Jobul `attribution` rulează întâi autotestul, apoi verificarea, ambele cu copia din `main`:

```bash
bash .github/scripts/test-check-attribution.sh              # autotestul, într-un depozit temporar
bash .github/scripts/check-attribution.sh origin/main..HEAD  # commit-urile ramurii tale
ATTRIBUTION_ALREADY_ON=refs/remotes/origin/main \
  bash .github/scripts/check-attribution.sh origin/feat/web..HEAD  # ca în CI, spre o ramură de domeniu
bash .github/scripts/check-attribution.sh --history HEAD     # toată istoria
PR_TITLE="…" PR_BODY="…" bash .github/scripts/check-attribution.sh
```

Un „nume” este unul dintre Claude, Anthropic, Fable, Opus, Sonnet, Haiku, Mythos, ChatGPT, OpenAI, `gpt-<cifră>…`, Codex, Copilot, Cursor, Gemini, Devin, Aider, ClaudeCode, ClaudeBot, CursorAgent, OpenCode, Windsurf, Jules. Contează doar ca un cuvânt întreg: `claude[bot]` și `claude-fable-5-2` se potrivesc, iar „Devinder” și „cursorul” nu. Cuvântul „devin” din „zonele devin aglomerate” este un nume întreg, dar o propoziție obișnuită nu pică: numele contează doar într-un trailer, imediat după o formulă de atribuire sau ca autor. Într-o adresă de email contează doar partea dinaintea lui `@`, plus domeniul `anthropic.com`.

Jobul pică și arată commit-ul și linia când:

- **Trailer.** O linie care, după spații, `>`, `*` sau `-`, este `<cheie>: <valoare>`, cu o cheie terminată în `-by` (`Co-Authored-By`, `Signed-off-by`, `Assisted-by`, `Generated-by` și altele, oricum scrise), iar valoarea conține un nume sau o adresă `@anthropic.com`.
- **Formulă de atribuire.** O linie care începe, după semne, emoji sau Markdown, eventual și după un număr de listă („1. ”), cu o formulă urmată direct de un nume, cu cel mult semne între ele (`[`, `**`, backtick). Formulele sunt:
  - în engleză: „generated with/by/using”, „made with/by”, „created with/by”, „written by/with”, „authored by”, „built with”, „co-authored by”, „assisted by”;
  - în română: „generat/generată/generate cu/de”, „scris/scrisă/scrise de”, „creat/creată/create cu/de”, „realizat/realizată/realizate cu”.
- **Identitate și linkuri.** Apare o identitate cu adresă Anthropic, în forma `Nume <…@anthropic.com>` (adresa pomenită în proză, ca în `CLAUDE.md`, nu pică), sau un link spre o sesiune de agent (`claude.ai/code/session_`, `chatgpt.com/codex/tasks/`, `app.devin.ai/sessions/`).
- **Subiect `aider:`.** Subiectul unui commit începe cu `aider:`.
- **Autor sau committer.** Autorul sau committer-ul unui commit are un nume sau o adresă ca mai sus.

Nu pică un nume pomenit ca subiect: „Route complex tasks to Fable”, „Mesajul către staff este generat cu Claude prin API” (formula nu este la începutul liniei) sau „Generated with `npm run api`; the agent uses Claude Opus” (după formulă nu urmează un nume). Commit-urile de merge se verifică la fel ca celelalte, inclusiv cele aduse pe a doua ramură a merge-ului.

### Cum se reformulează

Dacă descrierea unui PR pică pe o formulă, scoate numele uneltei din formulă sau spune direct ce face codul. Nu „Generat cu Claude”, ci „Mesajul se compune prin API-ul de modele”. Nu „Created with Copilot”, ci „Adds the login form”. Trailerele `…-by:` cu un agent și linkurile spre sesiuni se șterg.

Dacă pică un commit, scoate linia: `git commit --amend` pentru ultimul commit, altfel un rebase pe ramura ta, înainte de integrare. Apoi împinge din nou. O descriere de PR se editează direct, iar evenimentul `edited` o verifică din nou.

### Ce se verifică și cu ce

- **Cine judecă un PR.** Jobul rulează pe `pull_request_target`. GitHub ia atunci fluxul și commit-ul scos din ramura implicită (`main`), oricare ar fi baza PR-ului, deci fiecare PR, spre orice ramură, este judecat de `attribution.yml`, `check-attribution.sh` și autotestul din `main`. Un PR care schimbă sau șterge scriptul nu schimbă verificarea care îl judecă: schimbarea lui contează abia după integrare.
- **Ce nu se rulează niciodată.** Nimic din PR. Arborele scos este cel din `main`; commit-urile PR-ului se aduc doar ca obiecte git (`refs/pull/<n>/head`) și se citesc doar cu `git rev-list` și `git log`. Jetonul jobului are doar drept de citire, nu rămâne în `.git/config` și servește doar la `git fetch`. Numărul PR-ului și cele două SHA-uri se verifică înainte de folosire (cifre, respectiv 40 de caractere hexazecimale). În acest flux nu se adaugă niciodată un checkout al vârfului PR-ului, un secret, o permisiune de scriere sau un `run:` care scrie direct text din eveniment; antetul din `attribution.yml` spune de ce.
- **Ce se verifică.** Commit-urile dintre baza și vârful PR-ului, fără cele la care se ajunge din `refs/remotes/origin/main` (un PR spre o ramură de domeniu rămasă în urmă aduce des commit-uri din `main`, iar ele au fost judecate la intrarea acolo), plus titlul și descrierea. Ref-ul este dat complet, ca o etichetă numită `origin/main` să nu-l poată umbri; dat scurt, scriptul îl caută întâi în `refs/remotes/`.
- **Limita rămasă: `ci.yml` rulează copia din PR.** Autotestele din jobul `changes` și alegerea joburilor folosesc scripturile din PR; ele nu judecă atribuirea, dar un PR care atinge `.github/` își poate slăbi propriul CI. Orice PR care atinge `.github/` se citește deci de un om sau de orchestrator înainte de integrare. Tot așa, o schimbare a lui `attribution.yml` nu se poate dovedi pe propriul PR: rulează abia după integrare.
- **Ramuri rămase în urmă.** O ramură de domeniu neadusă la zi din `main` are încă fluxul vechi, pe `pull_request`. Cât rezultatul integrării unui PR spre ea conține fluxul vechi, rulează două joburi `attribution`, unul cu copia din `main`, celălalt cu copia din PR; amândouă trebuie să fie verzi. După ce ramura se aduce la zi din `main`, rămâne doar primul. Grupurile de rulare țin cont de eveniment, deci nu se opresc unul pe altul.
- **Ce nu se citește.** Verificarea citește doar commit-urile (autor, committer, mesaj), titlul și descrierea PR-ului. Conținutul fișierelor (cod, documentație, `AUTHORS`, `CONTRIBUTORS`, `package.json`) nu este citit: partea aceea a regulii din `CLAUDE.md` rămâne în grija celui care verifică PR-ul.
- **La un push pe `main`.** Se verifică commit-urile dintre vechiul și noul vârf. Dacă vechiul vârf este zero sau nu se cunoaște, se verifică toată istoria până la noul vârf (`--history`, câteva zeci de secunde).
- **Textele PR-ului.** Titlul și descrierea ajung la script doar prin variabilele de mediu `PR_TITLE` și `PR_BODY`, niciodată scrise direct într-o comandă. Un text cu `` ` ``, `$(…)` sau ghilimele nu se execută.
