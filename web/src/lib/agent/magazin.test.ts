import assert from "node:assert/strict";
import { test } from "node:test";
import { LISTA_DECIZII } from "./din-api.exemple.ts";
import { MESAJ_FARA_RASPUNS, creeazaZbor } from "./flux.ts";
import { BATAIE_MS, type ParteCeruta, type Transport, creeazaMagazin, magazinLenes } from "./magazin.ts";
import type { RaspunsDecizii } from "./rute";
import type { Actiune, Decizie, InstantaneuAgent, TablouAgent } from "./tipuri";

// --- Unelte de test: un ceas și o rețea conduse de test ---

function ceas() {
  let acum = 0;
  let id = 0;
  const timere = new Map<number, { la: number; f: () => void }>();
  return {
    programeaza(ms: number, f: () => void) {
      const i = id++;
      timere.set(i, { la: acum + ms, f });
      return () => void timere.delete(i);
    },
    acum: () => acum,
    timere: () => timere.size,
    /** Trece timpul și rulează timerele ajunse la termen, în ordine. */
    async treci(ms: number) {
      const tinta = acum + ms;
      for (;;) {
        const urm = [...timere.entries()].filter(([, t]) => t.la <= tinta).sort((a, b) => a[1].la - b[1].la)[0];
        if (!urm) break;
        timere.delete(urm[0]);
        acum = urm[1].la;
        urm[1].f();
        await gol();
      }
      acum = tinta;
      await gol();
    },
  };
}

const gol = () => new Promise((r) => setImmediate(r));

const ACUM = Date.UTC(2025, 6, 12, 18, 41);

const actiune = (stare: Actiune["stare"], extra: Partial<Actiune> = {}): Actiune => ({
  id: "a",
  fel: "move_staff",
  text: "Mut 2 angajați.",
  treapta: "automata",
  stare,
  loc: null,
  sePoateAnula: stare === "aplicata",
  ...extra,
});
const decizie = (id: string, revizie: number, stare: Actiune["stare"] = "propusa", minut = 30): Decizie => ({
  id,
  laOra: "21:30",
  declansator: "x",
  rezumat: `Decizia ${id}`,
  motiv: "x",
  dovezi: [],
  actiuni: [actiune(stare)],
  rezultat: null,
  simulat: true,
  fel: "actiune",
  revizie,
  moment: Date.UTC(2025, 6, 12, 18, minut),
});

const instantaneu = (decizii: Decizie[], revizie: number, extra: Partial<InstantaneuAgent> = {}): InstantaneuAgent => ({
  ceas: { acumMs: ACUM, viteza: 1, merge: true },
  simulat: true,
  agent: { ok: true, date: { mod: "supravegheat", stare: { fel: "activ" } } },
  decizii: { ok: true, date: { decizii, revizie } },
  porti: { ok: true, date: [] },
  scor: { ok: true, date: null },
  reguli: { ok: true, date: [{ id: "r1", text: "Nu lăsa punctul medical sub doi oameni.", adaugataLa: "11:02" }] },
  ...extra,
});

/** O rețea de test: răspunde cu ce i se spune și ține minte fiecare cerere. */
function retea() {
  const cereri: string[] = [];
  let pe: Parameters<Transport["flux"]>[0] | null = null;
  let fluxuri = 0;
  type Retea = {
    cereri: string[];
    tablou: (parti: ParteCeruta[] | null) => InstantaneuAgent | Promise<InstantaneuAgent>;
    dupa: (revizie: number) => RaspunsDecizii | Promise<RaspunsDecizii>;
    comanda: (cale: string, metoda: string, corp?: unknown) => unknown;
    fluxDeschise: () => number;
    pe: () => Parameters<Transport["flux"]>[0] | null;
    transport: Transport;
  };
  const r: Retea = {
    cereri,
    tablou: () => instantaneu([decizie("d1", 10)], 10),
    dupa: (_revizie: number): RaspunsDecizii | Promise<RaspunsDecizii> => ({ ok: true, decizii: [], revizie: _revizie }),
    comanda: () => null,
    fluxDeschise: () => fluxuri,
    pe: () => pe,
    transport: {
      async citeste(parti) {
        cereri.push(`tablou ${parti?.join(",") ?? "toate"}`);
        return r.tablou(parti);
      },
      async citesteDupa(revizie) {
        cereri.push(`dupa ${revizie}`);
        return r.dupa(revizie);
      },
      async trimite(cale, metoda, corp) {
        cereri.push(`${metoda} ${cale}`);
        return r.comanda(cale, metoda, corp);
      },
      flux(x) {
        fluxuri++;
        pe = x;
        cereri.push("flux");
        return () => {
          fluxuri--;
          pe = null;
          cereri.push("flux inchis");
        };
      },
    },
  };
  return r;
}

const stari = (t: TablouAgent) => t.decizii.map((d) => `${d.id}@${d.revizie}:${d.actiuni.map((a) => a.stare).join(",")}`);

/** O decizie a contractului, pentru mesajele fluxului live. */
const deciziaApi = (revision: number, status: "proposed" | "applied" | "undone" = "applied") => {
  const d = structuredClone(LISTA_DECIZII.decisions[0]);
  d.revision = revision;
  d.actions[0].status = status;
  return d;
};
const ID_API = LISTA_DECIZII.decisions[0].id;

// --- Testele ---

test("fără abonați nu se creează nimic; magazinul apare la prima abonare", () => {
  let create = 0;
  const c = ceas();
  const r = retea();
  const lenes = magazinLenes(() => {
    create++;
    return creeazaMagazin(r.transport, c);
  });
  // Exact ce face pagina cu secțiunea oprită: modulul se încarcă, dar nu se abonează nimeni.
  assert.equal(lenes.stare().stare.fel, "necitit");
  assert.equal(create, 0);
  assert.deepEqual(r.cereri, []);
  assert.equal(c.timere(), 0);
  const opreste = lenes.abonare(() => {});
  assert.equal(create, 1);
  lenes.abonare(() => {})();
  assert.equal(create, 1, "o singură dată");
  opreste();
});

test("la abonare: citește tabloul, deschide fluxul, bate; la plecare: închide tot, fără timere rămase", async () => {
  const c = ceas();
  const r = retea();
  const m = creeazaMagazin(r.transport, c);
  let anunturi = 0;
  const opreste = m.abonare(() => anunturi++);
  await gol();
  assert.deepEqual(r.cereri, ["tablou toate", "flux"]);
  assert.deepEqual(stari(m.stare()), ["d1@10:propusa"]);
  assert.equal(m.stare().mod, "supravegheat");
  assert.ok(anunturi > 0);
  assert.equal(c.timere(), 1);
  opreste();
  assert.equal(c.timere(), 0);
  assert.equal(r.fluxDeschise(), 0);
  // Nimic nu mai rulează după plecare.
  await c.treci(60_000);
  assert.deepEqual(r.cereri, ["tablou toate", "flux", "flux inchis"]);
});

test("cât fluxul nu merge, tabloul se citește la 5 secunde; cu fluxul deschis, nu", async () => {
  const c = ceas();
  const r = retea();
  const m = creeazaMagazin(r.transport, c);
  const opreste = m.abonare(() => {});
  await gol();
  await c.treci(BATAIE_MS);
  await c.treci(BATAIE_MS);
  assert.equal(r.cereri.filter((x) => x === "tablou toate").length, 3, "prima citire și două bătăi");
  r.pe()!.deschis();
  await gol();
  const inainte = r.cereri.length;
  await c.treci(BATAIE_MS * 3);
  assert.deepEqual(r.cereri.slice(inainte), [], "fluxul merge: nicio citire în plus");
  // Fluxul cade: citirile reîncep.
  r.pe()!.inchis();
  await c.treci(BATAIE_MS);
  assert.equal(r.cereri.at(-1), "tablou toate");
  opreste();
});

test("la deschiderea fluxului se cer schimbările de după ultima revizie; la redeschidere, la fel", async () => {
  const c = ceas();
  const r = retea();
  r.dupa = (rev) => (rev === 10 ? { ok: true, decizii: [decizie("d2", 11)], revizie: 11 } : { ok: true, decizii: [], revizie: rev });
  const m = creeazaMagazin(r.transport, c);
  const opreste = m.abonare(() => {});
  await gol();
  r.pe()!.deschis();
  await gol();
  assert.ok(r.cereri.includes("dupa 10"));
  assert.deepEqual(stari(m.stare()), ["d1@10:propusa", "d2@11:propusa"]);
  // Pe flux, revizia urcă la 15.
  const d = deciziaApi(15);
  r.pe()!.mesaj("decision", d);
  // Fluxul cade și revine: se cere de la 15, nu de la 10.
  r.pe()!.inchis();
  r.pe()!.deschis();
  await gol();
  assert.equal(r.cereri.at(-1), "dupa 15");
  opreste();
});

test("o decizie venită pe flux apare fără o citire; una mai veche nu o înlocuiește pe cea nouă", async () => {
  const c = ceas();
  const r = retea();
  r.tablou = () => instantaneu([], 0);
  const m = creeazaMagazin(r.transport, c);
  const opreste = m.abonare(() => {});
  await gol();
  r.pe()!.deschis();
  await gol();
  r.pe()!.mesaj("decision", deciziaApi(20, "applied"));
  assert.deepEqual(stari(m.stare()), [`${ID_API}@20:aplicata`]);
  // Lista sau un răspuns întârziat aduce versiunea 19: rămâne 20.
  r.pe()!.mesaj("decision", deciziaApi(19, "proposed"));
  assert.deepEqual(stari(m.stare()), [`${ID_API}@20:aplicata`]);
  r.pe()!.mesaj("decision", deciziaApi(21, "undone"));
  assert.deepEqual(stari(m.stare()), [`${ID_API}@21:anulata`]);
  // Un mesaj stricat nu strică nimic.
  r.pe()!.mesaj("decision", { id: 5 });
  assert.equal(m.stare().decizii.length, 1);
  opreste();
});

test("lista și fluxul se suprapun: nicio decizie pierdută sau dublată", async () => {
  const c = ceas();
  const r = retea();
  // Lista răspunde abia după ce pe flux au venit două schimbări.
  let raspunde: (x: InstantaneuAgent) => void = () => {};
  r.tablou = () => new Promise((g) => (raspunde = g));
  const m = creeazaMagazin(r.transport, c);
  const opreste = m.abonare(() => {});
  await gol();
  r.pe()!.deschis();
  r.pe()!.mesaj("decision", deciziaApi(43, "undone"));
  // Lista, la revizia 42, are aceeași decizie la 42 și încă una.
  raspunde(instantaneu([{ ...decizie(ID_API, 42, "aplicata") }, decizie("d0", 41, "aplicata", 10)], 42));
  await gol();
  assert.deepEqual(stari(m.stare()), [`${ID_API}@43:anulata`, "d0@41:aplicata"]);
  assert.ok(r.cereri.includes("dupa 42"), "după listă, se cer schimbările de după revizia ei");
  opreste();
});

test("golirea serii: deciziile dispar și lista se citește din nou; o citire pornită înainte nu le aduce înapoi", async () => {
  const c = ceas();
  const r = retea();
  const m = creeazaMagazin(r.transport, c);
  const opreste = m.abonare(() => {});
  await gol();
  r.pe()!.deschis();
  await gol();
  assert.equal(m.stare().decizii.length, 1);
  // O citire a porților e în curs când vine golirea.
  let raspunde: (x: InstantaneuAgent) => void = () => {};
  r.tablou = () => new Promise((g) => (raspunde = g));
  r.pe()!.mesaj("operations_updated", { as_of: "2025-07-12T18:41:00Z", topics: ["operations"] });
  r.pe()!.mesaj("operations_updated", { as_of: "2025-07-12T18:41:01Z", topics: ["decisions"] });
  assert.deepEqual(m.stare().decizii, []);
  raspunde(instantaneu([decizie("d1", 10)], 10));
  await gol();
  assert.deepEqual(m.stare().decizii, [], "lista de dinainte de golire nu se folosește");
  r.tablou = () => instantaneu([], 10);
  raspunde = () => {};
  await gol();
  assert.ok(r.cereri.includes("tablou decizii"), "lista se citește din nou");
  assert.deepEqual(m.stare().decizii, []);
  opreste();
});

test("operations_updated recitește doar porțile și scorul", async () => {
  const c = ceas();
  const r = retea();
  const m = creeazaMagazin(r.transport, c);
  const opreste = m.abonare(() => {});
  await gol();
  r.pe()!.mesaj("operations_updated", { as_of: "2025-07-12T18:41:00Z", topics: ["gate_staffing"] });
  await gol();
  assert.equal(r.cereri.at(-1), "tablou porti");
  r.pe()!.mesaj("agent", { event_id: "e", mode: "off", status: "off", available: true, updated_at: "2026-12-13T09:14:05Z" });
  assert.equal(m.stare().mod, "oprit");
  opreste();
});

test("acceptul: răspunsul serverului înlocuiește decizia, și când nimeni nu mai ascultă", async () => {
  const c = ceas();
  const r = retea();
  r.comanda = () => ({ ok: true, decizie: decizie("d1", 11, "in_executie") });
  const m = creeazaMagazin(r.transport, c);
  const zbor = creeazaZbor();
  const opreste = m.abonare(() => {});
  await gol();
  const raspuns = zbor.ruleaza("d1", "accepta", () => m.comenzi.accepta("d1"));
  assert.deepEqual(zbor.stare().inZbor, { d1: "accepta" });
  opreste(); // omul pleacă din secțiune înainte de răspuns
  assert.deepEqual(await raspuns, { ok: true });
  assert.deepEqual(stari(m.stare()), ["d1@11:in_executie"]);
  assert.deepEqual(zbor.stare(), { inZbor: {}, erori: {} });
  assert.equal(c.timere(), 0);
  assert.ok(r.cereri.includes("POST /api/server/agent/decizii/d1/accepta"));
});

test("un 409 arată textul rutei și decizia proaspătă", async () => {
  const c = ceas();
  const r = retea();
  r.comanda = () => ({ ok: false, cod: "nu_mai_merge", text: "Decizia nu mai așteaptă acceptul: a fost respinsă sau a expirat.", decizie: decizie("d1", 12, "expirata") });
  const m = creeazaMagazin(r.transport, c);
  const opreste = m.abonare(() => {});
  await gol();
  assert.deepEqual(await m.comenzi.accepta("d1"), { ok: false, mesaj: "Decizia nu mai așteaptă acceptul: a fost respinsă sau a expirat." });
  assert.deepEqual(stari(m.stare()), ["d1@12:expirata"]);
  opreste();
});

test("fără legătură sau cu un răspuns care nu e al rutei: mesajul „nu a ajuns la server”", async () => {
  const c = ceas();
  const r = retea();
  const m = creeazaMagazin(r.transport, c);
  r.comanda = () => {
    throw new Error("rețea");
  };
  assert.deepEqual(await m.comenzi.respinge("d1"), { ok: false, mesaj: MESAJ_FARA_RASPUNS });
  r.comanda = () => "<html>";
  assert.deepEqual(await m.comenzi.anuleaza("d1"), { ok: false, mesaj: MESAJ_FARA_RASPUNS });
});

test("modul: starea de după vine de la server; un eșec întoarce textul", async () => {
  const c = ceas();
  const r = retea();
  const m = creeazaMagazin(r.transport, c);
  const opreste = m.abonare(() => {});
  await gol();
  let corp: unknown;
  r.comanda = (_c, _m, x) => {
    corp = x;
    return { ok: true, mod: "autonom", stare: { fel: "activ" } };
  };
  assert.deepEqual(await m.comenzi.schimbaModul("autonom"), { ok: true });
  assert.deepEqual(corp, { mod: "autonom" });
  assert.equal(m.stare().mod, "autonom");
  r.comanda = () => ({ ok: false, cod: "negasit", text: "Serverul nu are agentul de operațiuni." });
  assert.deepEqual(await m.comenzi.schimbaModul("oprit"), { ok: false, mesaj: "Serverul nu are agentul de operațiuni." });
  assert.equal(m.stare().mod, "autonom");
  opreste();
});

test("ștergerea unei reguli: dispare la reușită și când serverul nu o mai are; altfel rămâne, cu textul", async () => {
  const c = ceas();
  const r = retea();
  const m = creeazaMagazin(r.transport, c);
  const opreste = m.abonare(() => {});
  await gol();
  r.comanda = () => ({ ok: false, cod: "retea", text: "Serverul nu răspunde. Încearcă din nou." });
  assert.deepEqual(await m.comenzi.stergeRegula("r1"), { ok: false, mesaj: "Serverul nu răspunde. Încearcă din nou." });
  assert.equal(m.stare().reguli.length, 1);
  r.comanda = () => ({ ok: false, cod: "negasit", text: "Regula nu mai există." });
  assert.deepEqual(await m.comenzi.stergeRegula("r1"), { ok: true });
  assert.equal(m.stare().reguli.length, 0);
  assert.equal(r.cereri.at(-1), "DELETE /api/server/agent/reguli/r1");
  opreste();
});

test("o regulă nouă: apare în listă din răspunsul rutei, fără o citire nouă; eșecul întoarce textul", async () => {
  const c = ceas();
  const r = retea();
  const m = creeazaMagazin(r.transport, c);
  const opreste = m.abonare(() => {});
  await gol();
  const regula = { id: "r9", text: "Nu lăsa medicul singur.", adaugataLa: "21:40" };
  let corp: unknown;
  r.comanda = (_cale, _metoda, x) => {
    corp = x;
    return { ok: true, regula };
  };
  const citiri = r.cereri.filter((x) => x.startsWith("tablou")).length;
  assert.deepEqual(await m.adaugaRegula("Nu lăsa medicul singur."), { ok: true });
  assert.equal(r.cereri.at(-1), "POST /api/server/agent/reguli");
  assert.deepEqual(corp, { text: "Nu lăsa medicul singur." });
  assert.deepEqual(m.stare().reguli.map((x) => x.id), ["r1", "r9"]);
  assert.equal(r.cereri.filter((x) => x.startsWith("tablou")).length, citiri);
  // Lista citită din nou, care o are și ea, nu o dublează.
  r.tablou = () => instantaneu([decizie("d1", 10)], 10, { reguli: { ok: true, date: [{ id: "r1", text: "x", adaugataLa: "11:02" }, regula] } });
  r.pe()!.inchis();
  await c.treci(BATAIE_MS);
  assert.deepEqual(m.stare().reguli.map((x) => x.id), ["r1", "r9"]);
  r.comanda = () => ({ ok: false, cod: "limita_reguli", text: "Sunt deja 20 de reguli. Șterge una ca să o poți salva pe aceasta." });
  assert.deepEqual(await m.adaugaRegula("încă una"), { ok: false, mesaj: "Sunt deja 20 de reguli. Șterge una ca să o poți salva pe aceasta." });
  r.comanda = () => {
    throw new Error("rețea");
  };
  assert.deepEqual(await m.adaugaRegula("încă una"), { ok: false, mesaj: MESAJ_FARA_RASPUNS });
  r.comanda = () => ({ ok: true, regula: { id: 5 } });
  assert.deepEqual(await m.adaugaRegula("încă una"), { ok: false, mesaj: MESAJ_FARA_RASPUNS }, "un răspuns fără regulă validă nu adaugă nimic");
  assert.equal(m.stare().reguli.length, 2);
  opreste();
});

test("magazinul leneș trimite regula nouă tot prin magazinul creat la nevoie", async () => {
  let create = 0;
  const r = retea();
  r.comanda = () => ({ ok: true, regula: { id: "r9", text: "x", adaugataLa: "21:40" } });
  const l = magazinLenes(() => {
    create++;
    return creeazaMagazin(r.transport, ceas());
  });
  assert.equal(create, 0);
  assert.deepEqual(await l.adaugaRegula("x"), { ok: true });
  assert.equal(create, 1);
});

test("ruta panoului nu răspunde: fiecare parte spune „fără date”, agentul e indisponibil, nimic ca zero", async () => {
  const c = ceas();
  const r = retea();
  r.tablou = () => {
    throw new Error("404");
  };
  const m = creeazaMagazin(r.transport, c);
  const opreste = m.abonare(() => {});
  await gol();
  const t = m.stare();
  assert.equal(t.stare.fel, "indisponibil");
  assert.deepEqual(Object.keys(t.faraDate).sort(), ["decizii", "porti", "reguli", "scor"]);
  opreste();
});

test("la întoarcere, tabloul se citește din nou", async () => {
  const c = ceas();
  const r = retea();
  const m = creeazaMagazin(r.transport, c);
  m.abonare(() => {})();
  await gol();
  r.tablou = () => instantaneu([decizie("d1", 10), decizie("d9", 30, "aplicata", 50)], 30);
  const opreste = m.abonare(() => {});
  await gol();
  assert.equal(r.cereri.filter((x) => x === "tablou toate").length, 2);
  assert.deepEqual(stari(m.stare()), ["d9@30:aplicata", "d1@10:propusa"]);
  opreste();
});

test("termenele propunerilor merg cu ceasul serii, la fiecare bătaie", async () => {
  const c = ceas();
  const r = retea();
  const expira = ACUM + 6 * 60_000;
  r.tablou = () => instantaneu([{ ...decizie("p", 1), actiuni: [actiune("propusa", { expiraLaMs: expira, expiraInMin: 6 })] }], 1, { ceas: { acumMs: ACUM, viteza: 12, merge: true } });
  const m = creeazaMagazin(r.transport, c);
  const opreste = m.abonare(() => {});
  await gol();
  r.pe()!.deschis();
  await c.treci(BATAIE_MS * 3); // 15 s reale × 12 = 3 minute ale serii
  assert.equal(m.stare().decizii[0].actiuni[0].expiraInMin, 3);
  // Simularea se oprește: termenul nu mai scade.
  r.pe()!.mesaj("clock", { now: new Date(ACUM + 3 * 60_000).toISOString().replace(".000", ""), speed: 12, running: false });
  await c.treci(BATAIE_MS * 3);
  assert.equal(m.stare().decizii[0].actiuni[0].expiraInMin, 3);
  opreste();
});
