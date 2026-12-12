# CI

GitHub Actions rulează verificările existente ale fiecărui domeniu la orice PR (în orice ramură) și la orice push pe `main`. Un job roșu înseamnă că domeniul lui este stricat; nu se integrează până nu se face verde.

## Ce rulează

`workflows/ci.yml`:

| Job | Ce verifică | Local, din rădăcina repo-ului |
| --- | --- | --- |
| `contracts-map` | Contractele (scheme generate, exemple, Redocly, clientul TypeScript), copia hărții din backend, regulile hărții demo | `contracts/scripts/check.sh`<br>`map/copiaza-in-backend.sh --check`<br>`(cd simulator && uv run festflow-sim map check)` |
| `backend` | `pytest` cu un PostgreSQL cu PostGIS real (aceeași imagine ca `backend/tests/conftest.py`) | `(cd backend && uv run pytest)`: cere Docker pornit sau `TEST_POSTGRES_DSN` spre o bază goală, doar de test |
| `simulator` | Lint, format, teste (inclusiv seara de aur) | `cd simulator && uv run ruff check . && uv run ruff format --check . && uv run pytest` |
| `web` | Lint, teste, build, clientul API generat la zi | `cd web && npm ci && npm run lint && npm test && npm run build`<br>`npm run api && git diff --exit-code -- src/lib/api/schema.d.ts` |
| `design` | Fișierele din `design/generated/` sunt la zi cu `tokens.json` | `node design/build.mjs --check` |
| `sensors` | Fiecare `sensors/tests/test_*.py`, rulat ca script | `cd sensors && for t in tests/test_*.py; do python3 "$t" \|\| break; done` (cu `pyserial` și `zeroconf` instalate) |

Aplicația iOS nu are job: cere un runner macOS.

Pași informativi (`continue-on-error: true`), care pot fi roșii fără să pice jobul:

- `web`, „Clientul API generat este la zi”: pe `main`, `web/src/lib/api/schema.d.ts` a rămas în urmă față de `contracts/openapi.yaml`. Când echipa web îl regenerează (`npm run api`), se scoate `continue-on-error` din `ci.yml`.

`workflows/attribution.yml` are un singur job, `attribution`, descris mai jos.

Ambele fluxuri au doar drept de citire (`contents: read`), nu folosesc secrete și nu fac deploy. O rulare nouă pe aceeași ramură o oprește pe cea veche.

## Regula de atribuire

`CLAUDE.md` cere ca agenții AI să nu apară niciodată drept contribuitori. Jobul `attribution` rulează întâi autotestul, apoi verificarea:

```bash
bash .github/scripts/test-check-attribution.sh             # autotestul, într-un depozit temporar
bash .github/scripts/check-attribution.sh origin/main..HEAD # commit-urile ramurii tale
PR_TITLE="…" PR_BODY="…" bash .github/scripts/check-attribution.sh
```

Pică, arătând commit-ul și linia, când:

- un commit are o linie `Co-Authored-By:` sau `Signed-off-by:` (orice majuscule) care numește un agent, un model sau un furnizor (Claude, Anthropic, Fable, Opus, Sonnet, Haiku, Mythos, ChatGPT, OpenAI, `gpt-<cifră>`, Codex, Copilot, Cursor, Gemini, Devin, Aider);
- mesajul unui commit, titlul sau descrierea PR-ului conține `noreply@anthropic.com`, linia „🤖 Generated with” ori „generated with”, „generat cu”, „co-authored by”, „written by” sau „created by” urmat pe aceeași linie de unul dintre nume;
- autorul sau committer-ul unui commit are un astfel de nume sau o adresă `@anthropic.com`.

Un nume de model pomenit ca subiect („Route complex tasks to Fable”, „Add Claude API client”) nu pică. Commit-urile de merge se verifică la fel ca celelalte; merge-urile făcute de GitHub (`GitHub <noreply@github.com>`, adrese `users.noreply.github.com`) trec.

La un PR se verifică commit-urile dintre baza și vârful lui, plus titlul și descrierea; la `edited` se verifică din nou, deci o descriere corectată face jobul verde. La un push pe `main` se verifică commit-urile dintre vechiul și noul vârf. Titlul și descrierea ajung la script doar prin variabilele de mediu `PR_TITLE` și `PR_BODY`, niciodată scrise direct într-o comandă, așa că un text cu `` ` ``, `$(…)` sau ghilimele nu se execută.

Dacă jobul pică pe un commit al tău: scoate linia (`git commit --amend` pentru ultimul commit, altfel un rebase pe ramura ta, înainte să fie integrată) și împinge din nou. Pe o descriere de PR: editeaz-o.
