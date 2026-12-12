// Construiește design/machete/index.html: toate pozele din poze/, grupate pe issue-uri, pentru review.
// Folosire: node design/machete/kit/galerie.mjs
import { existsSync, readdirSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const poze = readdirSync(join(root, "poze")).filter((f) => f.endsWith(".png")).sort();

// Pagina din care s-a făcut poza: planse/nume.html sau, pentru capturile simulatorului, planse/40-simulator/inainte.html.
const plansa = (f) => {
  const nume = f.replace(".png", "");
  if (existsSync(join(root, "planse", nume + ".html"))) return `planse/${nume}.html`;
  const [, dosar, pagina] = nume.match(/^(.*)-([^-]+)$/) ?? [];
  return `planse/${dosar}/${pagina}.html`;
};

// Prefixul fișierului spune ce arată planșa și ce issue-uri acoperă.
const grupuri = [
  ["Tema", [
    ["01", "Culori", "#166"], ["02", "Text, distanțe, raze, durate", "#166 · #168"], ["41", "Aceeași temă în cele trei aplicații", "#166 · #195"],
  ]],
  ["Piese comune pe iPhone", [
    ["03", "Butoane", "#169"], ["04", "Card, rând, titlu de secțiune, separator", "#170"], ["05", "Se încarcă, gol, eroare", "#171"],
    ["06", "Selectorul de seară", "#172"], ["07", "Bara de file, titluri, „Date simulate”, pictograme", "#173 · #174 · #175"],
    ["08", "Iconița, culoarea de accent, lansarea", "#187"], ["32", "Coperte și ilustrații", "#191"],
  ]],
  ["Ecranele aplicației", [
    ["10", "Bilet", "#176 · #190"], ["11", "Scanarea biletului", "#177"], ["12", "Program", "#178 · #190"], ["13", "Harta", "#179 · #190"],
    ["20", "Festivaluri", "#180 · #190"], ["21", "Pagina unui festival", "#181"], ["22", "Cumpărarea biletului", "#182"],
    ["23", "Explicația localizării", "#186"], ["30", "Fila „Festivalul tău”", "#183 · #188 · #190"], ["31", "Povestea „Festivalul tău”", "#185"],
  ]],
  ["Simulator", [["40", "Camera de control pe variabilele temei", "#194"]]],
  ["Model", [["00", "Planșa-model a kitului", "kit"]]],
];

// Ce rămâne de hotărât la review, pe scurt. Fiecare rând trimite la poza unde se vede.
const deHotarat = [
  ["Tema, #166", [
    ["Conturul butonului secundar și al câmpurilor (<code>control</code>) are 1,6–2,1:1 față de fundal, sub pragul de 3:1. Propunere: un token separat de contur, fără să schimbăm <code>control</code>.", "01-culori-b"],
    ["Promenada pe tema deschisă: <code>#0B7FAB</code> are 4,22:1 pe fundal. Machetele folosesc <code>#0A759E</code> (4,83:1).", "01-culori-b"],
    ["Angajații în panou sunt azi pătrate albe, iar <code>--ff-staff</code> nu e folosit. Ori panoul trece la violet, ori simulatorul rămâne pe alb.", "41-aceeasi-tema"],
    ["Pragurile de încărcare din simulator se aliniază la cele din panou, 80 % și 100 % (azi 50/85 % pe hartă și 70/90 % în tabel).", "40-simulator"],
    ["Telefoanele echipei în simulator: albastrul „ești aici” sau inelul roz al elementului ales.", "41-aceeasi-tema"],
    ["Razele din simulator rămân de 5–8 px sau devin pastile.", "40-simulator"],
    ["Numele tokenilor noi: <code>--ff-space-*</code>, <code>--ff-duration-*</code>, <code>--ff-position</code> și grupul <code>type.ios</code>.", "41-aceeasi-tema"],
    ["Trei culori au câte două sensuri: rozul (brand și „cu bilet”), roșul (eroare și „peste capacitate”), auriul (în simulator, „aproape plin” și avertisment).", "41-aceeasi-tema"],
  ]],
  ["iPhone", [
    ["Iconița aplicației: A Bilet (recomandată), B Flux sau C Monogram F.", "08-iconita-lansare-a"],
    ["Cardul de poveste din „Al tău”: indigo (ales) sau roz.", "30-festivalul-tau-c"],
    ["Un al cincilea rol de afiș în poveste, <code>p-giant</code> de 250.", "31-poveste-a"],
    ["Cumpărarea în doi pași; azi este un singur ecran.", "22-cumparare-a"],
    ["Pagina festivalului ascunde bara de file când are butonul fixat jos.", "21-festival-a"],
    ["Cardul din catalog e mai scurt: sloganul și „de la … lei” trec pe pagina festivalului.", "20-festivaluri-a"],
    ["Scanerul rămâne deschis la un cod greșit. E o schimbare de comportament.", "11-scanare"],
    ["„Ai ales” în Program: listă în ordinea preferinței (recomandată) sau grupată pe seri.", "12-program-b"],
    ["Etichetele de pe hartă au nevoie de ancore în datele hărții sau de o regulă de așezare.", "13-harta-a"],
    ["Texte: „Renunță” în loc de „Păstrează”; „Configurări” sau „Setări” (de verificat pe un iPhone în română); „Când folosești aplicația” în loc de „În timpul utilizării”; „Promenadă, acces liber” în loc de „Acces liber, promenadă”.", "23-localizare-a"],
    ["Pastila „Date simulate” la mărimile mari de text și bara de file pe iOS 26 față de iOS 17/18.", "07-file-titluri-a"],
    ["Ilustrațiile stărilor goale sunt pătrate, 360×360; cele vechi erau 480×320.", "32-ilustratii"],
  ]],
  ["Fără poză", [
    ["Issue-urile #167, #192 și #193 nu au nimic de desenat: sunt muncă de cod și de curățenie.", ""],
  ]],
];

const hotarari = deHotarat.map(([titlu, randuri]) => `<div><h3>${titlu}</h3><ul>${randuri.map(([text, poza]) =>
  `<li>${text}${poza && poze.includes(poza + ".png") ? ` <a href="poze/${poza}.png" target="_blank">${poza}</a>` : ""}</li>`).join("")}</ul></div>`).join("\n");

const sectiuni = grupuri.map(([titlu, planse], i) => {
  const carduri = planse.map(([prefix, nume, issue]) => {
    const fisiere = poze.filter((f) => f.startsWith(prefix + "-"));
    if (!fisiere.length) return `<article class="lipsa"><h3>${nume}</h3><p>${issue} · fără poză încă</p></article>`;
    return fisiere.map((f) => `<article><a href="poze/${f}" target="_blank"><img loading="lazy" src="poze/${f}" alt="${nume}"></a><h3>${nume}</h3><p>${issue} · <a href="poze/${f}" target="_blank">${f}</a> · <a href="${plansa(f)}" target="_blank">planșa HTML</a></p></article>`).join("\n");
  }).join("\n");
  return `<section id="g${i}"><h2>${titlu}</h2><div class="grila">${carduri}</div></section>`;
}).join("\n");

writeFileSync(join(root, "index.html"), `<!doctype html>
<html lang="ro">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>FestFlow · machetele temei unice</title>
<style>
  :root { color-scheme: dark; }
  * { box-sizing: border-box; margin: 0; }
  body { background: #07070a; color: #f5f5f8; font: 400 15px/22px -apple-system, system-ui, sans-serif; padding: 40px clamp(16px, 4vw, 56px) 80px; }
  h1 { font-size: 30px; line-height: 36px; letter-spacing: -.02em; }
  header p { color: #a0a0b4; max-width: 760px; margin-top: 8px; }
  header a, article p a { color: #ffa0d1; }
  h2 { font-size: 20px; margin: 44px 0 16px; }
  .grila { display: grid; grid-template-columns: repeat(auto-fill, minmax(420px, 1fr)); gap: 20px; }
  article { background: #111117; border: 1px solid #22222a; border-radius: 18px; padding: 12px 12px 14px; }
  article img { display: block; width: 100%; height: 300px; object-fit: cover; object-position: top left; border-radius: 12px; background: #16161b; }
  article h3 { font-size: 15px; margin: 12px 4px 2px; }
  article p { color: #a0a0b4; font-size: 13px; margin: 0 4px; word-break: break-word; }
  article.lipsa { border-style: dashed; }
  .hotarari { display: grid; grid-template-columns: repeat(auto-fit, minmax(380px, 1fr)); gap: 20px 40px; background: #111117; border: 1px solid #22222a; border-radius: 18px; padding: 20px 24px; }
  .hotarari h3 { font-size: 15px; margin-bottom: 8px; }
  .hotarari ul { padding-left: 18px; color: #c9c9d6; font-size: 14px; line-height: 21px; }
  .hotarari li { margin-bottom: 8px; }
  .hotarari a { color: #ffa0d1; white-space: nowrap; }
  code { font: 500 13px ui-monospace, SFMono-Regular, Menlo, monospace; color: #f5f5f8; white-space: nowrap; }
  nav { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 20px; }
  nav a { color: #f5f5f8; text-decoration: none; border: 1px solid #33333d; border-radius: 999px; padding: 4px 12px; font-size: 13px; }
</style>
</head>
<body>
<header>
  <h1>Machetele temei unice</h1>
  <p>Poze făcute înainte de implementare, pentru issue-urile cu eticheta <b>design</b>. Deciziile temei sunt în <a href="TEMA.md">TEMA.md</a>. Nimic nu este implementat încă. Un clic pe o poză o deschide la mărimea întreagă.</p>
  <nav><a href="#de-hotarat">De hotărât</a>${grupuri.map(([t], i) => `<a href="#g${i}">${t}</a>`).join("")}</nav>
</header>
<section id="de-hotarat"><h2>De hotărât la review</h2><div class="hotarari">${hotarari}</div></section>
${sectiuni}
</body>
</html>
`);
console.log(`index.html: ${poze.length} poze`);
