// Scoate din tokens.json fișierele pentru fiecare aplicație: `node design/build.mjs`.
// Cu `--check` nu scrie nimic, ci spune dacă fișierele generate au rămas în urmă.
import { mkdirSync, readFileSync, readdirSync, writeFileSync } from "node:fs";
import { dirname } from "node:path";
import { fileURLToPath } from "node:url";

const cale = (f) => fileURLToPath(new URL(f, import.meta.url));
const { color, radius, type } = JSON.parse(readFileSync(cale("tokens.json"), "utf8"));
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
  ...["brand", "ticket", "promenade", "staff", "forecast", "loadLow", "loadHigh", "loadFull", "error"].map((c) => [c, "surface", 3]),
];
const slabe = ["dark", "light"].flatMap((tema) =>
  PERECHI.map(([a, b, minim]) => [a, b, minim, contrast(color[a][tema], color[b][tema])])
    .filter(([, , minim, c]) => c < minim)
    .map(([a, b, minim, c]) => `${tema}: ${a} pe ${b} are ${c.toFixed(2)}, minim ${minim}`),
);
if (slabe.length > 0) {
  console.error(`Contrast prea mic:\n${slabe.join("\n")}`);
  process.exit(1);
}

const culoriCss = (tema) => Object.entries(color).map(([n, c]) => `  --ff-${kebab(n)}: ${c[tema]};`).join("\n");
const css = `/* ${NOTA} */
:root {
${culoriCss("dark")}
${Object.entries(radius).map(([n, r]) => `  --ff-radius-${n}: ${r}px;`).join("\n")}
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
const swift = `// ${NOTA}

/// Culorile comune cu panoul și simulatorul, ca perechi pentru tema deschisă și cea întunecată.
nonisolated enum DesignTokens {
${Object.entries(color)
  .map(([n, c]) => `    /// ${c.use}.\n    static let ${n}: (light: UInt32, dark: UInt32) = (${hex(c.light)}, ${hex(c.dark)})`)
  .join("\n")}

${Object.entries(radius).map(([n, r]) => `    static let ${n}Radius: Double = ${r}`).join("\n")}
}
`;

// Pictogramele hărții, aceleași în toate aplicațiile: catalog pentru iPhone, modul pentru simulator.
const pictograme = readdirSync(cale("pictograme")).filter((f) => f.endsWith(".svg")).sort().map((f) => ({
  id: f.slice(0, -4),
  svg: readFileSync(cale(`pictograme/${f}`), "utf8").replaceAll("\r\n", "\n"),
}));
const json = (x) => `${JSON.stringify(x, null, 2)}\n`;
const info = { author: "xcode", version: 1 };
// Cât de plină e o zonă se vede doar în panou și în simulator, nu și pe harta vizitatorului.
const INCARCARE = ["lejer", "aproape-plin", "plin"];
const catalog = pictograme.filter(({ id }) => !INCARCARE.includes(id)).flatMap(({ id, svg }) => [
  [`generated/Pictograme.xcassets/harta-${id}.imageset/${id}.svg`, svg],
  [`generated/Pictograme.xcassets/harta-${id}.imageset/Contents.json`, json({
    images: [{ filename: `${id}.svg`, idiom: "universal" }],
    info,
    properties: { "preserves-vector-representation": true, "template-rendering-intent": "template" },
  })],
]);
const modul = `// ${NOTA}

/** Conținutul fiecărui SVG de 24 pe 24, desenat doar din linii. */
export const PICTOGRAME = {
${pictograme.map(({ id, svg }) => `  ${JSON.stringify(id)}: ${JSON.stringify(svg.match(/<svg[^>]*>(.*)<\/svg>/s)[1])},`).join("\n")}
};
`;

// Simulatorul servește doar fișierele din ui/, deci își ține copiile lui, scrise tot de aici.
const UI = "../simulator/src/festflow_sim/ui/stil";
const litere = readdirSync(cale("fonts")).map((f) => [`${UI}/${f}`, readFileSync(cale(`fonts/${f}`))]);

const text = (x) => (typeof x === "string" ? x : x.toString("latin1"));
let vechi = false;
for (const [f, continut] of [
  ["generated/tokens.css", css],
  ["generated/DesignTokens.swift", swift],
  ["generated/pictograme.js", modul],
  ["generated/Pictograme.xcassets/Contents.json", json({ info })],
  ...catalog,
  [`${UI}/tokens.css`, css],
  [`${UI}/pictograme.js`, modul],
  ...litere,
]) {
  if (!process.argv.includes("--check")) {
    mkdirSync(dirname(cale(f)), { recursive: true });
    writeFileSync(cale(f), continut);
    continue;
  }
  let peDisc = "";
  try {
    const citit = readFileSync(cale(f));
    peDisc = typeof continut === "string" ? citit.toString("utf8").replaceAll("\r\n", "\n") : text(citit);
  } catch {
    // Lipsește, deci e în urmă.
  }
  if (peDisc !== text(continut)) {
    vechi = true;
    console.error(`design/${f} e în urmă: rulează \`node design/build.mjs\`.`);
  }
}
process.exit(vechi ? 1 : 0);
