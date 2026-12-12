import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import { join, relative } from "node:path";
import { test } from "node:test";

/**
 * Tema comună (#195): în `web/src` nu stă nicio culoare proprie. Culorile vin din `design/tokens.json`, prin
 * variabilele din `globals.css`, deci o culoare scrisă direct sau o clasă din paleta Tailwind e o abatere.
 */
const SURSA = join(import.meta.dirname, "..");
/** Tipurile generate din contracte au exemple cu `#`, dar nu desenează nimic. */
const SARITE = new Set(["lib/api/schema.d.ts", "lib/culori.test.ts"]);

const fisiere = (dir: string): string[] =>
  readdirSync(dir, { withFileTypes: true }).flatMap((f) =>
    f.isDirectory() ? fisiere(join(dir, f.name)) : /\.(tsx?|css)$/.test(f.name) ? [join(dir, f.name)] : [],
  );

const DIRECTA = /#[0-9a-f]{3,8}\b|\b(?:rgba?|hsla?|oklch|oklab|lab|lch)\(/i;
const PALETA =
  /\b(?:bg|text|border|ring|fill|stroke|from|via|to|shadow|inset-shadow|outline|decoration|divide|accent|caret)-(?:white|black|slate|gray|zinc|neutral|stone|red|orange|amber|yellow|lime|green|emerald|teal|cyan|sky|blue|indigo|violet|purple|fuchsia|pink|rose)(?:-\d+)?\b/;
/** Un `#` care nu e culoare: numărul unui issue, o ancoră, un `id` de degrade din SVG. */
const ALTCEVA = /\(#\d+\)|url\(#[\w-]+\)|href="#/g;

test("nicio culoare scrisă direct și nicio clasă din paleta Tailwind", () => {
  const gasite: string[] = [];
  for (const cale of fisiere(SURSA)) {
    const nume = relative(SURSA, cale);
    if (SARITE.has(nume)) continue;
    readFileSync(cale, "utf8")
      .split("\n")
      .forEach((rand, i) => {
        const curat = rand.replace(ALTCEVA, "");
        const ce = DIRECTA.exec(curat)?.[0] ?? PALETA.exec(curat)?.[0];
        if (ce) gasite.push(`${nume}:${i + 1} ${ce}`);
      });
  }
  assert.deepEqual(gasite, []);
});
