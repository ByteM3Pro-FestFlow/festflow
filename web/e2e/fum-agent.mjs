// Testul de fum al paginii de supraveghere: drumul omului într-un browser adevărat. Pagina se deschide, o decizie
// sosește pe fluxul live, omul o acceptă cu PIN-ul, o anulează și oprește agentul. Pornește singur serverul de probă
// (`server-de-proba.mts`, în același proces) și `next start` cu `AGENT_UI=1`, apoi le oprește pe amândouă.
// Folosire: `npm run build`, apoi `npm run fum:agent [-- --port-panou 3049 --port-server 8049]`.
import { spawn } from "node:child_process";
import { randomBytes } from "node:crypto";
import { existsSync, mkdirSync } from "node:fs";
import net from "node:net";
import { join } from "node:path";
import { chromium } from "playwright-core";
import { creeazaServerDeProba } from "./server-de-proba.mts";

const WEB = join(import.meta.dirname, "..");
const REZULTATE = join(import.meta.dirname, "rezultate");
const arg = (nume, implicit) => {
  const i = process.argv.indexOf(nume);
  return i >= 0 && process.argv[i + 1] ? process.argv[i + 1] : implicit;
};
const PORT_PANOU = Number(arg("--port-panou", 3049));
const PORT_SERVER = Number(arg("--port-server", 8049));
const PANOU = `http://localhost:${PORT_PANOU}`;
const TOKEN = `fum-${randomBytes(16).toString("hex")}`;
const PIN = randomBytes(6).toString("hex");
const PIN_GRESIT = randomBytes(6).toString("hex");
const EV = "/v1/events/{event_id}";
const ACCEPT = `POST ${EV}/agent/decisions/{id}/accept`;
const UNDO = `POST ${EV}/agent/decisions/{id}/undo`;
const MOD_PUT = `PUT ${EV}/agent/mode`;
const LISTA = `GET ${EV}/agent/decisions`;

let verificari = 0;
let pagina = null;
let browser = null;
let panou = null;
let server = null;

class Picat extends Error {}

const ok = (text) => {
  verificari++;
  console.log(`OK ${text}`);
};
/** O verificare: OK cu ce s-a văzut, sau PICAT cu ce se aștepta și ce s-a văzut. */
function verifica(conditie, asteptat, vazut) {
  if (!conditie) throw new Picat(`PICAT ${asteptat}; s-a văzut: ${vazut}`);
  ok(`${asteptat} (${vazut})`);
}
/** Așteaptă un element; la depășire, PICAT cu textul dat. */
async function asteapta(locator, asteptat, ms = 5000, stare = "visible") {
  try {
    await locator.waitFor({ state: stare, timeout: ms });
  } catch {
    throw new Picat(`PICAT ${asteptat}; nu a apărut în ${ms / 1000} s`);
  }
  ok(asteptat);
}

function portLiber(port) {
  return new Promise((gata) => {
    const s = net.createServer();
    s.once("error", () => gata(false));
    s.listen(port, "127.0.0.1", () => s.close(() => gata(true)));
  });
}

async function opreste() {
  await browser?.close().catch(() => {});
  if (panou && panou.exitCode === null) {
    try {
      process.kill(-panou.pid, "SIGTERM");
    } catch {}
    await new Promise((gata) => {
      const t = setTimeout(() => {
        try {
          process.kill(-panou.pid, "SIGKILL");
        } catch {}
        gata();
      }, 5000);
      panou.once("exit", () => {
        clearTimeout(t);
        gata();
      });
    });
  }
  await server?.inchide().catch(() => {});
}

for (const semnal of ["SIGINT", "SIGTERM"]) {
  process.on(semnal, () => {
    console.log("Oprit de la tastatură; opresc panoul și serverul de probă.");
    void opreste().then(() => process.exit(130));
  });
}

async function pornestePanoul() {
  panou = spawn(process.execPath, [join(WEB, "node_modules/next/dist/bin/next"), "start", "-p", String(PORT_PANOU), "-H", "127.0.0.1"], {
    cwd: WEB,
    detached: true,
    stdio: ["ignore", "pipe", "pipe"],
    env: {
      ...process.env,
      AGENT_UI: "1",
      API_URL: `http://127.0.0.1:${PORT_SERVER}`,
      API_TOKEN: TOKEN,
      CONTROL_PIN: PIN,
      SIM_URL: "ws://127.0.0.1:9/ws",
      NODE_ENV: "production",
    },
  });
  let jurnal = "";
  panou.stdout.on("data", (b) => (jurnal += b));
  panou.stderr.on("data", (b) => (jurnal += b));
  const pana = Date.now() + 30_000;
  while (Date.now() < pana) {
    if (panou.exitCode !== null) throw new Picat(`PICAT panoul pornește; next start s-a oprit:\n${jurnal}`);
    try {
      const r = await fetch(`${PANOU}/api/server/agent`, { signal: AbortSignal.timeout(2000) });
      if (r.ok) return;
    } catch {}
    await new Promise((gata) => setTimeout(gata, 300));
  }
  throw new Picat(`PICAT panoul pornește în 30 s; jurnalul:\n${jurnal}`);
}

async function main() {
  if (!existsSync(join(WEB, ".next", "BUILD_ID"))) {
    console.error("Panoul nu este construit: rulează întâi `npm run build` în web/.");
    process.exit(2);
  }
  for (const port of [PORT_PANOU, PORT_SERVER]) {
    if (!(await portLiber(port))) {
      console.error(`Portul ${port} este ocupat; alege altul cu --port-panou sau --port-server.`);
      process.exit(2);
    }
  }
  try {
    browser = await chromium.launch(process.env.CHROME_PATH ? { executablePath: process.env.CHROME_PATH } : { channel: "chrome" });
  } catch {
    console.error("Nu găsesc Chrome: instalează Google Chrome sau dă calea lui în variabila CHROME_PATH.");
    process.exit(2);
  }

  server = creeazaServerDeProba({ token: TOKEN });
  await server.asculta(PORT_SERVER);
  await pornestePanoul();

  const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  pagina = await context.newPage();
  const erori = [];
  pagina.on("pageerror", (e) => erori.push(`eroare: ${e.message}`));
  pagina.on("console", (m) => {
    if (m.type() !== "error") return;
    const url = m.location().url;
    // Iertate: favicon-ul lipsă și 401-ul cu care o rută a agentului cere PIN-ul (așa e făcută cererea PIN-ului).
    if (url.includes("favicon") || (/\/api\/server\/agent\//.test(url) && m.text().includes("status of 401"))) return;
    erori.push(`consolă: ${m.text()} (${url})`);
  });
  let incarcari = 0;
  pagina.on("load", () => incarcari++);
  const focusPeBody = () => pagina.evaluate(() => document.activeElement === null || document.activeElement === document.body);

  // a. Pagina se deschide pe secțiunea „Agent”, fără decizii, cu modul serverului.
  await pagina.goto(`${PANOU}/admin`);
  const agent = pagina.getByRole("navigation", { name: "Secțiuni" }).getByRole("button", { name: /^Agent/ });
  await asteapta(agent, "a. secțiunea „Agent” apare în bara laterală");
  verifica((await agent.getAttribute("aria-current")) === "page", "a. „Agent” este secțiunea aleasă", `aria-current=${await agent.getAttribute("aria-current")}`);
  const moduri = pagina.getByRole("group", { name: "Modul agentului" });
  await asteapta(moduri.getByRole("button", { name: "Supravegheat", pressed: true }), "a. bara modului arată „Supravegheat”, modul serverului de probă");
  await asteapta(pagina.getByText("Agentul nu a luat încă nicio decizie în seara aceasta."), "a. nicio decizie încă");

  // b. O propunere nouă sosește pe fluxul live, fără reîncărcare.
  const listaInainte = server.numara(LISTA);
  const d = server.adaugaPropunere();
  const card = pagina.locator("article", { has: pagina.locator(`#flux-alege-${d.id}`) });
  await asteapta(card.getByText(d.summary), "b. cardul propunerii apare în cel mult 5 s");
  await asteapta(card.getByText("Așteaptă acceptul"), "b. cardul spune „Așteaptă acceptul”", 1000);
  verifica(incarcari === 1 && server.numara(LISTA) === listaInainte, "b. a sosit pe fluxul live, fără reîncărcare și fără o nouă citire a listei", `încărcări ${incarcari}, citiri noi ale listei ${server.numara(LISTA) - listaInainte}`);

  // c. Acceptă: PIN-ul se cere, unul greșit nu trece, cel bun trimite un singur accept, cu tokenul.
  await card.getByRole("button", { name: "Acceptă" }).click();
  const dialog = pagina.getByRole("dialog", { name: "PIN-ul operatorului" });
  await asteapta(dialog, "c. se deschide fereastra „PIN-ul operatorului”");
  await dialog.getByLabel("PIN").fill(PIN_GRESIT);
  await dialog.getByLabel("PIN").press("Enter");
  await asteapta(dialog.getByText("PIN greșit."), "c. un PIN greșit: „PIN greșit.”");
  verifica(server.numara(ACCEPT) === 0, "c. cu PIN-ul greșit serverul nu primește niciun accept", `${server.numara(ACCEPT)} acceptări`);
  await dialog.getByLabel("PIN").fill(PIN);
  await dialog.getByLabel("PIN").press("Enter");
  await asteapta(dialog, "c. fereastra se închide după PIN-ul bun", 5000, "hidden");
  await asteapta(card.getByText(/^Aplicată/), "c. cardul spune „Aplicată”");
  await asteapta(card.getByRole("button", { name: "Anulează" }), "c. cardul are butonul „Anulează”");
  const acceptari = server.apeluri(ACCEPT);
  verifica(acceptari.length === 1 && acceptari[0].cuToken, "c. serverul a primit exact un accept, cu tokenul", `${acceptari.length} acceptări, cu token: ${acceptari.map((a) => a.cuToken).join(",") || "–"}`);
  verifica(!(await focusPeBody()), "c. focusul nu a rămas pe <body>", await pagina.evaluate(() => document.activeElement?.tagName ?? "nimic"));

  // d. Anulează: PIN-ul ținut minte, fără fereastră; un singur undo.
  await card.getByRole("button", { name: "Anulează" }).click();
  await asteapta(card.getByText("Anulată"), "d. cardul ajunge „Anulată”");
  verifica(!(await dialog.isVisible()), "d. fereastra PIN-ului nu s-a mai deschis", (await dialog.isVisible()) ? "deschisă" : "închisă");
  const butoane = await card.getByRole("button", { name: /^(Acceptă|Respinge|Anulează)$/ }).count();
  verifica(butoane === 0, "d. cardul anulat nu mai are butoane", `${butoane} butoane`);
  const anulari = server.apeluri(UNDO);
  verifica(anulari.length === 1 && anulari[0].cuToken, "d. serverul a primit exact o anulare, cu tokenul", `${anulari.length} anulări`);
  verifica(!(await focusPeBody()), "d. focusul nu a rămas pe <body>", await pagina.evaluate(() => document.activeElement?.tagName ?? "nimic"));

  // e. Oprește agentul: „Oprit” trimite modul `off` din contract; după reîncărcare pagina arată modul serverului.
  await moduri.getByRole("button", { name: "Oprit" }).click();
  await asteapta(moduri.getByRole("button", { name: "Oprit", pressed: true }), "e. comutatorul arată „Oprit”");
  await asteapta(pagina.getByText("Agent oprit", { exact: true }), "e. bara spune „Agent oprit”");
  const moduriCerute = server.apeluri(MOD_PUT).map((a) => JSON.parse(a.corp).mode);
  verifica(moduriCerute.length === 1 && moduriCerute[0] === "off", "e. serverul a primit exact o schimbare de mod, la `off`", JSON.stringify(moduriCerute));
  verifica(!(await focusPeBody()), "e. focusul nu a rămas pe <body>", await pagina.evaluate(() => document.activeElement?.tagName ?? "nimic"));
  await pagina.reload();
  await asteapta(moduri.getByRole("button", { name: "Oprit", pressed: true }), "e. după reîncărcare, modul arătat este „Oprit”");
  verifica(server.mod() === "off", "e. modul arătat este cel al serverului", `serverul: ${server.mod()}`);

  // f. Pe tot drumul, nicio eroare în pagină (în afară de favicon).
  verifica(erori.length === 0, "f. nicio eroare în pagină sau în consolă", erori.join(" | ") || "niciuna");

  console.log(`FUM AGENT OK: ${verificari} verificări`);
}

try {
  await main();
  await opreste();
  process.exit(0);
} catch (e) {
  console.log(e instanceof Picat ? e.message : `PICAT ${e?.stack ?? e}`);
  if (pagina) {
    mkdirSync(REZULTATE, { recursive: true });
    const fisier = join(REZULTATE, `picat-${new Date().toISOString().replace(/[:.]/g, "-")}.png`);
    await pagina.screenshot({ path: fisier, fullPage: true }).catch(() => {});
    console.log(`Captura: ${fisier}`);
  }
  await opreste();
  process.exit(1);
}
