# web/ — panourile de staff și admin

Citește: `docs/07-panouri-web-design.md`. Pentru ce înseamnă cifrele: `docs/02-indicatori-si-prognoza.md`. Pentru marionetă și controlul simulatorului: `docs/09-simulator-harta-demo.md`.

- Next.js cu TypeScript, Tailwind CSS, shadcn/ui, piese din Watermelon UI, MapLibre GL, Playwright.
- Culorile, razele și spațierile stau într-un singur fișier de variabile; nu scrie o culoare direct într-o componentă.
- Componentele de bază se instalează o dată; taskurile doar le compun.
- Clientul API se generează din `contracts/` cu `openapi-typescript`.
- Orice cifră din panou are o unealtă MCP corespondentă (testul de paritate din CI).
- Fiecare PR de interfață atașează o captură de ecran.
- Doar agregate; eticheta „date simulate” este mereu vizibilă când datele sunt simulate.
