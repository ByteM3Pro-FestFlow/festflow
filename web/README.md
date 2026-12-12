# FestFlow web

Panoul live al serii, în Next.js, cu două roluri.

```bash
npm install
npm run dev     # http://localhost:3000
npm run lint
npm run build
```

| Adresă | Ce este |
| --- | --- |
| `/` | Alegerea rolului |
| `/admin` | Panoul, cu redistribuirea personalului și controlul simulării |
| `/user` | Panoul angajatului, cu sondajul „Pot merge / Nu pot” |

Ca să testezi fluxul, deschide `/admin` și `/user` în două taburi ale aceluiași browser.

Deocamdată nu există API în spate. Publicul vine din `src/lib/simulare.ts`, iar ceasul, personalul și cererile stau în `localStorage`, prin `src/lib/stare-demo.ts`; aceste două module se înlocuiesc cu clientul generat din `contracts/`. Locul hărții live este `src/components/panou/loc-harta.tsx`.

Culorile, razele și spațierile se schimbă doar în `src/app/globals.css`.
