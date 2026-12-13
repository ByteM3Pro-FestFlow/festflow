# Testul de fum al paginii de supraveghere

`npm run fum:agent` arată, într-un Chrome adevărat, drumul omului care supraveghează agentul: `/admin` se deschide pe „Agent”, o propunere sosește pe fluxul live fără reîncărcare, omul o acceptă cu PIN-ul (întâi unul greșit), o anulează fără să mai dea PIN-ul și oprește agentul cu „Oprit”. Pe drum verifică ce primește serverul (exact un accept, o anulare și o schimbare de mod la `off`, toate cu tokenul), că focusul nu rămâne pe `<body>` și că pagina nu are erori.

Cum se rulează: `npm run build`, apoi `npm run fum:agent` (opțional `-- --port-panou 3049 --port-server 8049`). Testul pornește singur serverul de probă (`server-de-proba.mts`, în același proces) și `next start` cu `AGENT_UI=1`, un token și un PIN generate la rulare, apoi le oprește pe amândouă, și la eșec, și la Ctrl-C. Chrome se ia din sistem sau din variabila `CHROME_PATH`. La eșec, captura ecranului ajunge în `e2e/rezultate/`, care nu intră în repo. Ultima linie la reușită: `FUM AGENT OK: <n> verificări`.

Serverul de probă urmează contractul prin tipuri: fiecare corp are tipul generat din `contracts/openapi.yaml` (`src/lib/api/schema.d.ts`), deci `npx tsc --noEmit` pică dacă se depărtează de el.

Ce nu dovedește: backendul adevărat, modelul și simulatorul. Nu rulează încă în CI: ar avea nevoie de panoul construit și de Chrome pe runner.
