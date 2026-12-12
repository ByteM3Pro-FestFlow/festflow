// Scoate din tokens.json fișierele pentru fiecare aplicație: `node design/build.mjs`.
// Cu `--check` nu scrie nimic, ci spune dacă fișierele generate au rămas în urmă.
import { readFileSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

const cale = (f) => fileURLToPath(new URL(f, import.meta.url));
const { color, story, radius, space, duration, type } = JSON.parse(readFileSync(cale("tokens.json"), "utf8"));
const kebab = (s) => s.replace(/[A-Z]/g, (l) => `-${l.toLowerCase()}`);
const NOTA = "Generat din design/tokens.json cu `node design/build.mjs`. Nu se editează de mână.";

// Contrastul minim, ca o culoare schimbată în grabă să nu facă textul ilizibil.
const lumina = (hex) => {
  const [r, g, b] = [1, 3, 5].map((i) => {
    const c = parseInt(hex.slice(i, i + 2), 16) / 255;
    return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
};
const contrast = (a, b) => {
  const [x, y] = [lumina(a), lumina(b)].sort((m, n) => n - m);
  return (x + 0.05) / (y + 0.05);
};
const PERECHI = [
  ...["background", "surface", "surfaceRaised"].flatMap((f) => [["text", f, 4.5], ["textSecondary", f, 4.5]]),
  ["onBrand", "brand", 4.5],
  ["onBrand", "brandEnd", 4.5],
  ...["brand", "ticket", "promenade", "staff", "forecast", "loadLow", "loadHigh", "loadFull", "error", "position"].map((c) => [c, "surface", 3]),
  // Pe iPhone promenada e și text, direct pe fundal.
  ["promenade", "background", 4.5],
  // Conturul unui buton sau al unui câmp trebuie să se vadă pe orice stă sub el.
  ...["background", "surface", "surfaceRaised"].map((f) => ["outline", f, 3]),
];
const slabe = ["dark", "light"].flatMap((tema) =>
  PERECHI.map(([a, b, minim]) => [a, b, minim, contrast(color[a][tema], color[b][tema])])
    .filter(([, , minim, c]) => c < minim)
    .map(([a, b, minim, c]) => `${tema}: ${a} pe ${b} are ${c.toFixed(2)}, minim ${minim}`),
);
// Cadrele poveștii au fundalul lor, același pe ambele teme.
for (const [n, p] of Object.entries(story)) {
  for (const [rol, minim] of [["text", 4.5], ["accent", 3]]) {
    const c = contrast(p[rol], p.background);
    if (c < minim) slabe.push(`poveste, ${n}: ${rol} pe fundal are ${c.toFixed(2)}, minim ${minim}`);
  }
}
if (slabe.length > 0) {
  console.error(`Contrast prea mic:\n${slabe.join("\n")}`);
  process.exit(1);
}

const culoriCss = (tema) => Object.entries(color).map(([n, c]) => `  --ff-${kebab(n)}: ${c[tema]};`).join("\n");
const css = `/* ${NOTA} */
:root {
${culoriCss("dark")}
${Object.entries(radius).map(([n, r]) => `  --ff-radius-${n}: ${r}px;`).join("\n")}
${Object.entries(space).map(([n, d]) => `  --ff-space-${n}: ${d}px;`).join("\n")}
${Object.entries(duration).map(([n, d]) => `  --ff-duration-${n}: ${d}s;`).join("\n")}
${Object.entries(type.roles)
  .map(([n, r]) => `  --ff-${n}-size: ${r.size / 16}rem;
  --ff-${n}-line: ${r.line / 16}rem;
  --ff-${n}-weight: ${r.weight};
  --ff-${n}-tracking: ${r.tracking}em;`)
  .join("\n")}
}

/* Tema deschisă, doar unde aplicația o cere. */
[data-theme="light"] {
${culoriCss("light")}
}
`;

const hex = (c) => `0x${c.slice(1).toUpperCase()}`;
const mare = (s) => s[0].toUpperCase() + s.slice(1);
const unice = (camp) => [...new Set(Object.values(type.ios).map((r) => r[camp]))];
const swift = `// ${NOTA}

/// Culorile comune cu panoul și simulatorul, ca perechi pentru tema deschisă și cea întunecată.
nonisolated enum DesignTokens {
${Object.entries(color)
  .map(([n, c]) => `    /// ${c.use}.\n    static let ${n}: (light: UInt32, dark: UInt32) = (${hex(c.light)}, ${hex(c.dark)})`)
  .join("\n")}

    /// Cele șase fundaluri plate ale poveștii „Festivalul tău”, aceleași pe ambele teme.
${Object.entries(story)
  .map(([n, p]) => `    static let story${mare(n)}: (background: UInt32, text: UInt32, accent: UInt32) = (${hex(p.background)}, ${hex(p.text)}, ${hex(p.accent)})`)
  .join("\n")}

${Object.entries(radius).map(([n, r]) => `    static let ${n}Radius: Double = ${r}`).join("\n")}

    /// Distanțele, pe o grilă de 4. Marginea laterală a ecranului este \`spaceL\`.
${Object.entries(space).map(([n, d]) => `    static let space${mare(n)}: Double = ${d}`).join("\n")}

    /// Duratele de mișcare, în secunde. Cu „Reducere mișcare” rămâne doar \`durationReduced\`.
${Object.entries(duration).map(([n, d]) => `    static let duration${mare(n)}: Double = ${d}`).join("\n")}

    /// Stilul de text din iOS de care e legat un rol, ca textul să crească odată cu mărimea aleasă în sistem.
    nonisolated enum TextStyle: Sendable { case ${unice("style").join(", ")} }
    nonisolated enum TextWeight: Sendable { case ${unice("weight").join(", ")} }
    nonisolated struct TextRole: Sendable {
        let style: TextStyle
        let weight: TextWeight
        /// Mărimea la setarea obișnuită a sistemului, în puncte.
        let size: Double
        /// Cifre de lățime egală.
        let tabular: Bool
    }

    // Cele opt roluri de text de pe iPhone.
${Object.entries(type.ios)
  .map(([n, r]) => `    /// ${r.use}.\n    static let text${mare(n)} = TextRole(style: .${r.style}, weight: .${r.weight}, size: ${r.size}, tabular: ${r.tabular})`)
  .join("\n")}
}
`;

let vechi = false;
for (const [f, continut] of [["generated/tokens.css", css], ["generated/DesignTokens.swift", swift]]) {
  if (!process.argv.includes("--check")) writeFileSync(cale(f), continut);
  else {
    let peDisc = "";
    try {
      peDisc = readFileSync(cale(f), "utf8").replaceAll("\r\n", "\n");
    } catch {
      // Lipsește, deci e în urmă.
    }
    if (peDisc !== continut) {
      vechi = true;
      console.error(`design/${f} e în urmă: rulează \`node design/build.mjs\`.`);
    }
  }
}
process.exit(vechi ? 1 : 0);
