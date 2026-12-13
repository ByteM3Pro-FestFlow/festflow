import assert from "node:assert/strict";
import { test } from "node:test";
import { LISTA_DECIZII } from "./din-api.exemple.ts";
import { MESAJ_FARA_RASPUNS, creeazaZbor, eroareDecizie } from "./flux.ts";
import { BATAIE_MS, RAR_MS, type ParteCeruta, type Transport, creeazaMagazin, magazinLenes } from "./magazin.ts";
import { butoane, eticheta, etichetaActiune, textEticheta } from "./flux.ts";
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
  decizii: { ok: true, date: { decizii, revizie, necitite: [] } },
  porti: { ok: true, date: [] },
  scor: { ok: true, date: null },
  reguli: { ok: true, date: [{ id: "r1", text: "Nu lăsa punctul medical sub doi oameni.", sursa: "panou" }] },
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
    dupa: (_revizie: number): RaspunsDecizii | Promise<RaspunsDecizii> => ({ ok: true, decizii: [], revizie: _revizie, necitite: [] }),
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
  assert.equal(c.timere(), 2, "bătaia de 5 s și secunda ceasului");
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
  r.dupa = (rev) => (rev === 10 ? { ok: true, decizii: [decizie("d2", 11)], revizie: 11, necitite: [] } : { ok: true, decizii: [], revizie: rev, necitite: [] });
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
  // Fluxul cade și revine: se citește tot tabloul (serverul e acum la revizia 15), apoi se cere de la 15, nu de la 10.
  r.tablou = () => instantaneu([decizie("d1", 10)], 15);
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
  assert.deepEqual(await m.comenzi.accepta("d1"), { ok: false, mesaj: "Decizia nu mai așteaptă acceptul: a fost respinsă sau a expirat.", revizie: 12 });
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
  // Fără abonat, decizia se citește la punerea la zi de după eșec; mesajul poartă revizia ei.
  assert.deepEqual(await m.comenzi.respinge("d1"), { ok: false, mesaj: MESAJ_FARA_RASPUNS, revizie: 10 });
  r.comanda = () => "<html>";
  assert.deepEqual(await m.comenzi.anuleaza("d1"), { ok: false, mesaj: MESAJ_FARA_RASPUNS, revizie: 10 });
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
  const regula = { id: "r9", text: "Nu lăsa medicul singur.", sursa: "panou" as const };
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
  r.tablou = () => instantaneu([decizie("d1", 10)], 10, { reguli: { ok: true, date: [{ id: "r1", text: "x", sursa: "panou" as const }, regula] } });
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

test("o listă de reguli pornită înainte de o adăugare sau o ștergere din pagină nu o anulează", async () => {
  const c = ceas();
  const r = retea();
  const m = creeazaMagazin(r.transport, c);
  const opreste = m.abonare(() => {});
  await gol();
  assert.deepEqual(m.stare().reguli.map((x) => x.id), ["r1"]);
  // O citire a tabloului rămâne pe drum (fluxul a căzut, bătaia cere tot).
  let raspunde: (i: InstantaneuAgent) => void = () => {};
  r.tablou = () => new Promise((g) => (raspunde = g));
  r.pe()!.inchis();
  await c.treci(BATAIE_MS);
  // Cât e pe drum, omul salvează o regulă.
  const noua = { id: "r9", text: "Nu lăsa medicul singur.", sursa: "chat" as const };
  r.comanda = () => ({ ok: true, regula: noua });
  assert.deepEqual(await m.adaugaRegula(noua.text), { ok: true });
  // Lista veche ajunge după: nu o știe pe r9, deci nu se folosește.
  raspunde(instantaneu([decizie("d1", 10)], 10));
  await gol();
  assert.deepEqual(m.stare().reguli.map((x) => x.id), ["r1", "r9"]);
  // O citire pornită după salvare se folosește, ca de obicei.
  r.tablou = () => instantaneu([decizie("d1", 10)], 10, { reguli: { ok: true, date: [noua] } });
  await c.treci(BATAIE_MS);
  assert.deepEqual(m.stare().reguli.map((x) => x.id), ["r9"]);
  // La fel pentru o ștergere: lista veche, cu regula ștearsă, nu o aduce înapoi.
  r.tablou = () => new Promise((g) => (raspunde = g));
  await c.treci(BATAIE_MS);
  r.comanda = () => ({ ok: true });
  assert.deepEqual(await m.comenzi.stergeRegula("r9"), { ok: true });
  raspunde(instantaneu([decizie("d1", 10)], 10, { reguli: { ok: true, date: [noua] } }));
  await gol();
  assert.deepEqual(m.stare().reguli, []);
  opreste();
});

test("o regulă nouă la care omul renunță în fereastra PIN-ului: nimic adăugat, fără mesaj", async () => {
  const c = ceas();
  const r = retea();
  const m = creeazaMagazin(r.transport, c);
  const opreste = m.abonare(() => {});
  await gol();
  r.comanda = () => ({ ok: false, cod: "anulat", text: "Comanda nu a fost trimisă." });
  assert.deepEqual(await m.adaugaRegula("x"), { ok: false, mesaj: "", anulat: true });
  assert.deepEqual(m.stare().reguli.map((x) => x.id), ["r1"]);
  opreste();
});

test("magazinul leneș trimite regula nouă tot prin magazinul creat la nevoie", async () => {
  let create = 0;
  const r = retea();
  r.comanda = () => ({ ok: true, regula: { id: "r9", text: "x", sursa: "panou" } });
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


// --- O parte căzută se citește din nou (D2) ---

test("o parte căzută se citește singură la 5 s, cu fluxul deschis; una fără endpoint (404) la 30 s", async () => {
  const c = ceas();
  const r = retea();
  let decizii: InstantaneuAgent["decizii"] = { ok: false, text: "serverul a răspuns cu o eroare" };
  r.tablou = (parti) => {
    const tot = instantaneu([decizie("d1", 10)], 10, { decizii, agent: { ok: false, text: "serverul nu are încă agentul de operațiuni.", neimplementat: true } });
    if (!parti) return tot;
    const doar: InstantaneuAgent = { ceas: tot.ceas, simulat: tot.simulat };
    for (const p of parti) (doar as Record<string, unknown>)[p] = tot[p];
    return doar;
  };
  const m = creeazaMagazin(r.transport, c);
  const opreste = m.abonare(() => {});
  await gol();
  r.pe()!.deschis();
  await gol();
  assert.equal(m.stare().faraDate.decizii, "serverul a răspuns cu o eroare");
  r.cereri.length = 0;
  await c.treci(BATAIE_MS);
  assert.deepEqual(r.cereri, ["tablou decizii"], "doar partea căzută, nu și agentul fără endpoint");
  decizii = { ok: true, date: { decizii: [decizie("d1", 10)], revizie: 10, necitite: [] } };
  await c.treci(BATAIE_MS);
  assert.equal(m.stare().faraDate.decizii, undefined);
  assert.deepEqual(m.stare().decizii.map((d) => d.id), ["d1"]);
  r.cereri.length = 0;
  await c.treci(BATAIE_MS * 3);
  assert.ok(!r.cereri.includes("tablou decizii"), "partea revenită nu se mai citește");
  // Agentul fără endpoint: la 30 s de la ultima încercare.
  await c.treci(RAR_MS - BATAIE_MS * 5);
  assert.ok(r.cereri.some((x) => x.startsWith("tablou") && x.includes("agent")), r.cereri.join(" | "));
  opreste();
});

test("când fluxul revine după ce a căzut, se citește tot tabloul din nou", async () => {
  const c = ceas();
  const r = retea();
  const m = creeazaMagazin(r.transport, c);
  const opreste = m.abonare(() => {});
  await gol();
  r.pe()!.deschis();
  await gol();
  r.cereri.length = 0;
  r.pe()!.inchis();
  r.pe()!.deschis();
  await gol();
  assert.equal(r.cereri[0], "tablou toate");
  opreste();
});

test("pagina pornește cu serverul căzut; serverul revine: fluxul se redeschide și totul vine", async () => {
  const c = ceas();
  const r = retea();
  const jos = { ok: false as const, text: "serverul nu răspunde" };
  r.tablou = () => ({ ceas: null, simulat: null, agent: jos, decizii: jos, porti: jos, scor: jos, reguli: jos });
  const m = creeazaMagazin(r.transport, c);
  const opreste = m.abonare(() => {});
  await gol();
  r.pe()!.inchis(); // fluxul nu se deschide cât serverul e jos
  assert.equal(m.stare().stare.fel, "indisponibil");
  r.tablou = () => instantaneu([decizie("d1", 10)], 10);
  r.pe()!.deschis();
  await gol();
  assert.equal(m.stare().stare.fel, "activ");
  assert.deepEqual(m.stare().faraDate, {});
  assert.equal(m.stare().decizii.length, 1);
  opreste();
});

test("regulile nu au mesaj live: se citesc din nou la 30 s cât cineva se uită", async () => {
  const c = ceas();
  const r = retea();
  const m = creeazaMagazin(r.transport, c);
  const opreste = m.abonare(() => {});
  await gol();
  r.pe()!.deschis();
  await gol();
  r.cereri.length = 0;
  await c.treci(RAR_MS - BATAIE_MS);
  assert.deepEqual(r.cereri, []);
  await c.treci(BATAIE_MS);
  assert.deepEqual(r.cereri, ["tablou reguli"]);
  opreste();
  r.cereri.length = 0;
  await c.treci(RAR_MS * 3);
  assert.deepEqual(r.cereri, [], "fără abonați, nicio cerere");
});

// --- Răspunsuri vechi (D3, D4) ---

test("o citire pornită înainte de un mesaj live `agent` nu îi înlocuiește starea, nici la eșec, nici la reușită", async () => {
  const c = ceas();
  const r = retea();
  const m = creeazaMagazin(r.transport, c);
  const opreste = m.abonare(() => {});
  await gol();
  r.pe()!.deschis();
  await gol();
  let raspunde: (x: InstantaneuAgent) => void = () => {};
  r.tablou = () => new Promise((g) => (raspunde = g));
  r.pe()!.inchis(); // bătaia citește tot tabloul, iar serverul întârzie
  await c.treci(BATAIE_MS);
  r.pe()!.mesaj("agent", { event_id: "e", mode: "supervised", status: "running", available: true, updated_at: "2026-12-13T09:14:05Z" });
  raspunde(instantaneu([decizie("d1", 10)], 10, { agent: { ok: false, text: "serverul nu a răspuns la timp." } }));
  await gol();
  assert.deepEqual(m.stare().stare, { fel: "activ" });
  assert.equal(m.stare().mod, "supravegheat");
  // La fel o reușită veche: modul „oprit” de dinainte nu se întoarce.
  r.pe()!.mesaj("agent", { event_id: "e", mode: "autonomous", status: "running", available: true, updated_at: "2026-12-13T09:14:06Z" });
  r.tablou = () => new Promise((g) => (raspunde = g));
  await c.treci(BATAIE_MS);
  r.pe()!.mesaj("agent", { event_id: "e", mode: "autonomous", status: "running", available: true, updated_at: "2026-12-13T09:14:07Z" });
  raspunde(instantaneu([decizie("d1", 10)], 10, { agent: { ok: true, date: { mod: "oprit", stare: { fel: "oprit" } } } }));
  await gol();
  assert.equal(m.stare().mod, "autonom");
  opreste();
});

test("răspunsul unei comenzi pornite înainte de golirea serii nu aduce înapoi o decizie ștearsă", async () => {
  const c = ceas();
  const r = retea();
  let raspunde: (x: unknown) => void = () => {};
  r.comanda = () => new Promise((g) => (raspunde = g));
  const m = creeazaMagazin(r.transport, c);
  const zbor = creeazaZbor();
  const opreste = m.abonare(() => {});
  await gol();
  r.pe()!.deschis();
  await gol();
  const rezultat = zbor.ruleaza("d1", "accepta", () => m.comenzi.accepta("d1"));
  await gol();
  r.tablou = () => instantaneu([], 0); // după golire, serverul nu mai are nicio decizie
  r.pe()!.mesaj("operations_updated", { as_of: "2025-07-12T18:41:01Z", topics: ["decisions"] });
  assert.deepEqual(m.stare().decizii, []);
  raspunde({ ok: true, decizie: decizie("d1", 11, "in_executie") });
  assert.deepEqual(await rezultat, { ok: true });
  assert.deepEqual(m.stare().decizii, [], "decizia ștearsă nu revine");
  assert.deepEqual(zbor.stare(), { inZbor: {}, erori: {} }, "comanda nu mai e în zbor");
  opreste();
});

test("o listă cu revizia mai mică decât cea știută înseamnă o seară luată de la capăt: deciziile vechi pleacă", async () => {
  const c = ceas();
  const r = retea();
  r.tablou = () => instantaneu([decizie("d1", 40), decizie("d2", 51, "aplicata", 40)], 51);
  const m = creeazaMagazin(r.transport, c);
  const opreste = m.abonare(() => {});
  await gol();
  assert.equal(m.stare().decizii.length, 2);
  // Fluxul era căzut cât seara s-a golit; lista nouă are o singură decizie, la revizia 3.
  r.tablou = () => instantaneu([decizie("n1", 3)], 3);
  await c.treci(BATAIE_MS);
  assert.deepEqual(stari(m.stare()), ["n1@3:propusa"]);
  opreste();
});

// --- Comenzi eșuate (N1, N12) ---

test("o comandă fără răspuns: se pun la zi deciziile; dacă s-a aplicat totuși, eroarea dispare", async () => {
  const c = ceas();
  const r = retea();
  const m = creeazaMagazin(r.transport, c);
  const opreste = m.abonare(() => {});
  await gol();
  r.pe()!.deschis();
  await gol();
  r.comanda = () => ({ ok: false, cod: "timp", text: "Serverul nu a răspuns la timp. Încearcă din nou." });
  r.dupa = (rev) => ({ ok: true, decizii: [decizie("d1", 11, "in_executie")], revizie: Math.max(rev, 11), necitite: [] });
  r.cereri.length = 0;
  assert.deepEqual(await m.comenzi.accepta("d1"), { ok: true });
  assert.deepEqual(r.cereri, ["POST /api/server/agent/decizii/d1/accepta", "dupa 10"]);
  assert.deepEqual(stari(m.stare()), ["d1@11:in_executie"]);
  opreste();
});

test("o comandă fără răspuns, iar serverul nu a schimbat nimic: butoanele rămân, cu textul erorii", async () => {
  const c = ceas();
  const r = retea();
  const m = creeazaMagazin(r.transport, c);
  const zbor = creeazaZbor();
  const opreste = m.abonare(() => {});
  await gol();
  r.pe()!.deschis();
  await gol();
  r.comanda = () => ({ ok: false, cod: "timp", text: "Serverul nu a răspuns la timp. Încearcă din nou." });
  assert.deepEqual(await zbor.ruleaza("d1", "accepta", () => m.comenzi.accepta("d1")), {
    ok: false,
    mesaj: "Serverul nu a răspuns la timp. Încearcă din nou.",
    revizie: 10,
  });
  assert.ok(r.cereri.includes("dupa 10"));
  assert.deepEqual(stari(m.stare()), ["d1@10:propusa"], "propunerea rămâne, cu butoanele ei");
  assert.deepEqual(zbor.stare().inZbor, {});
  // Rețeaua cade de tot: aceeași regulă.
  r.comanda = () => {
    throw new Error("rețea");
  };
  assert.deepEqual(await m.comenzi.accepta("d1"), { ok: false, mesaj: MESAJ_FARA_RASPUNS, revizie: 10 });
  opreste();
});

test("un 404 la o comandă: cardul rămâne, fără butoane, cu „Decizia nu mai există pe server.”", async () => {
  const c = ceas();
  const r = retea();
  const m = creeazaMagazin(r.transport, c);
  const opreste = m.abonare(() => {});
  await gol();
  r.comanda = () => ({ ok: false, cod: "negasit", text: "Decizia nu mai există pe server." });
  assert.deepEqual(await m.comenzi.accepta("d1"), { ok: true });
  const d = m.stare().decizii[0];
  assert.equal(d.negasita, true);
  assert.equal(textEticheta(eticheta(d)), "Decizia nu mai există pe server.");
  assert.equal(m.asteaptaAccept(), 0);
  opreste();
});

// --- Ceasul serii (D5, N6) ---

test("ceasul serii merge în pagină o dată pe secundă, după viteza lui; „seara la …” vine și din mesajul live", async () => {
  const c = ceas();
  const r = retea();
  const expira = ACUM + 40 * 60_000;
  r.tablou = () =>
    instantaneu([{ ...decizie("p", 1), actiuni: [actiune("propusa", { expiraLaMs: expira })] }], 1, { ceas: { acumMs: ACUM, viteza: 24, merge: true } });
  const m = creeazaMagazin(r.transport, c);
  const opreste = m.abonare(() => {});
  await gol();
  r.pe()!.deschis();
  await gol();
  const text = () => textEticheta(eticheta(m.stare().decizii[0], m.stare().ceas));
  // 18:41 UTC este 21:41 la București; 40 de minute ale serii la 24× sunt 100 s reale.
  assert.equal(m.stare().oraSerii, "21:41");
  assert.equal(text(), "Așteaptă acceptul · expiră la 22:21 · în circa 1 min");
  await c.treci(11_000);
  assert.equal(text(), "Așteaptă acceptul · expiră la 22:21 · în circa 89 s");
  await c.treci(1_000);
  assert.equal(text(), "Așteaptă acceptul · expiră la 22:21 · în circa 88 s", "o secundă reală mai târziu");
  // Mesajul live: ceasul stă la 22:00. (Citirile de reguli de acum înainte nu mai aduc ceasul vechi al testului.)
  r.tablou = () => ({ ceas: null, simulat: null, reguli: { ok: true, date: [] } });
  r.pe()!.mesaj("clock", { mode: "simulated", now: new Date(ACUM + 19 * 60_000).toISOString(), speed: 72, running: false });
  assert.equal(m.stare().oraSerii, "22:00");
  assert.equal(text(), "Așteaptă acceptul · expiră la 22:21 · ceasul serii stă");
  await c.treci(10_000);
  assert.equal(m.stare().oraSerii, "22:00", "ceasul oprit nu merge");
  // Pornește la 72×: 21 de minute ale serii sunt 17,5 s reale.
  r.pe()!.mesaj("clock", { mode: "simulated", now: new Date(ACUM + 19 * 60_000).toISOString(), speed: 72, running: true });
  assert.equal(text(), "Așteaptă acceptul · expiră la 22:21 · în circa 18 s");
  await c.treci(18_000);
  assert.equal(text(), "Așteaptă acceptul · expiră la 22:21 · acum");
  opreste();
});

test("ceasul care nu a răspuns la încărcare se cere din nou; o citire veche nu înlocuiește un ceas live mai nou", async () => {
  const c = ceas();
  const r = retea();
  r.tablou = (parti) => instantaneu([], 0, { ceas: null, ...(parti && { agent: undefined, decizii: undefined, porti: undefined, scor: undefined, reguli: undefined }) });
  const m = creeazaMagazin(r.transport, c);
  const opreste = m.abonare(() => {});
  await gol();
  r.pe()!.deschis();
  await gol();
  assert.equal(m.stare().oraSerii, "–");
  r.cereri.length = 0;
  r.tablou = () => ({ ceas: { acumMs: ACUM, viteza: 1, merge: true }, simulat: null });
  await c.treci(BATAIE_MS);
  assert.deepEqual(r.cereri, ["tablou "], "doar ceasul");
  assert.equal(m.stare().oraSerii, "21:41");
  // O citire pornește, apoi vine un mesaj `clock`: citirea întârziată nu îl înlocuiește.
  let raspunde: (x: InstantaneuAgent) => void = () => {};
  r.tablou = () => new Promise((g) => (raspunde = g));
  r.pe()!.mesaj("operations_updated", { as_of: "2025-07-12T18:41:00Z", topics: ["gate_staffing"] });
  r.pe()!.mesaj("clock", { mode: "simulated", now: new Date(ACUM + 60 * 60_000).toISOString(), speed: 1, running: false });
  raspunde({ ceas: { acumMs: ACUM, viteza: 1, merge: true }, simulat: null, porti: { ok: true, date: [] } });
  await gol();
  assert.equal(m.stare().oraSerii, "22:41");
  opreste();
});

test("o decizie stricată din fluxul live se numără", async () => {
  const c = ceas();
  const r = retea();
  const m = creeazaMagazin(r.transport, c);
  const opreste = m.abonare(() => {});
  await gol();
  r.pe()!.mesaj("decision", { id: "rupta" });
  assert.deepEqual(m.stare().necitite, ["rupta"]);
  opreste();
});

test("o comandă la care omul renunță (PIN): nimic nu se schimbă, nu se pun la zi deciziile, niciun mesaj", async () => {
  const c = ceas();
  const r = retea();
  const m = creeazaMagazin(r.transport, c);
  const opreste = m.abonare(() => {});
  await gol();
  r.comanda = () => ({ ok: false, cod: "anulat", text: "Comanda nu a fost trimisă." });
  r.cereri.length = 0;
  const anulat = { ok: false, mesaj: "", anulat: true };
  assert.deepEqual(await m.comenzi.accepta("d1"), anulat);
  assert.deepEqual(await m.comenzi.schimbaModul("oprit"), anulat);
  assert.deepEqual(await m.comenzi.stergeRegula("r1"), anulat);
  assert.deepEqual(stari(m.stare()), ["d1@10:propusa"]);
  assert.equal(m.stare().mod, "supravegheat");
  assert.equal(m.stare().reguli.length, 1);
  assert.ok(!r.cereri.some((x) => x.startsWith("dupa") || x.startsWith("tablou")), r.cereri.join(" | "));
  opreste();
});

test("problema 330: anularea unei decizii cu o mutare anulabilă și o notificare: notificarea rămâne „Aplicată”, cu motivul serverului", async () => {
  const c = ceas();
  const r = retea();
  const mutare = (stare: Actiune["stare"], sePoateAnula: boolean): Actiune => ({ ...actiune(stare), id: "m", fel: "move_staff", sePoateAnula, aplicataLa: "21:30" });
  const notificare = (extra: Partial<Actiune> = {}): Actiune => ({
    ...actiune("aplicata"),
    id: "n",
    fel: "notify_visitors",
    text: "Notific vizitatorii.",
    sePoateAnula: false,
    aplicataLa: "21:30",
    ...extra,
  });
  const cu = (rev: number, actiuni: Actiune[]): Decizie => ({ ...decizie("d1", rev, "aplicata"), actiuni });
  r.tablou = () => instantaneu([cu(10, [mutare("aplicata", true), notificare()])], 10);
  const m = creeazaMagazin(r.transport, c);
  const opreste = m.abonare(() => {});
  await gol();
  const d0 = m.stare().decizii[0];
  assert.equal(butoane(d0).anuleaza, true, "mutarea se poate anula");
  assert.equal(butoane({ ...d0, actiuni: [d0.actiuni[1]] }).anuleaza, false, "notificarea singură, nu");
  r.comanda = () => ({ ok: true, decizie: cu(11, [mutare("anulata", false), notificare({ anulareRefuzata: "o notificare trimisă nu se poate retrage" })]) });
  assert.deepEqual(await m.comenzi.anuleaza("d1"), { ok: true });
  const d1 = m.stare().decizii[0];
  assert.equal(textEticheta(etichetaActiune(d1.actiuni[0])), "Anulată");
  assert.equal(textEticheta(etichetaActiune(d1.actiuni[1])), "Aplicată la 21:30");
  assert.equal(etichetaActiune(d1.actiuni[1]).nota, "Anularea a fost refuzată: o notificare trimisă nu se poate retrage");
  assert.equal(butoane(d1).anuleaza, false);
  opreste();
});

// --- Comenzile modului și ale regulilor, păzite în magazin (B3) ---

test("o schimbare de mod în zbor: a doua nu pleacă, iar starea în zbor se vede și după ce pagina revine", { timeout: 2000 }, async () => {
  const c = ceas();
  const r = retea();
  let raspunde: (x: unknown) => void = () => {};
  r.comanda = () => new Promise((g) => (raspunde = g));
  const m = creeazaMagazin(r.transport, c);
  const opreste = m.abonare(() => {});
  await gol();
  r.cereri.length = 0;
  const prima = m.comenzi.schimbaModul("oprit");
  await gol();
  assert.equal(m.stare().modInZbor, "oprit");
  opreste(); // omul pleacă din secțiune
  const opreste2 = m.abonare(() => {}); // și revine
  await gol();
  assert.equal(m.stare().modInZbor, "oprit", "la întoarcere, comutatorul arată cererea în zbor");
  assert.deepEqual(await m.comenzi.schimbaModul("autonom"), { ok: false, mesaj: "", anulat: true }, "a doua nu pleacă");
  assert.equal(r.cereri.filter((x) => x.startsWith("POST /api/server/agent/mod")).length, 1);
  raspunde({ ok: true, mod: "oprit", stare: { fel: "oprit" } });
  assert.deepEqual(await prima, { ok: true });
  assert.equal(m.stare().modInZbor, null);
  assert.equal(m.stare().mod, "oprit");
  opreste2();
});

test("ștergerea unei reguli în zbor: a doua nu pleacă, iar rândul arată „Se șterge…” și după revenire", { timeout: 2000 }, async () => {
  const c = ceas();
  const r = retea();
  let raspunde: (x: unknown) => void = () => {};
  r.comanda = () => new Promise((g) => (raspunde = g));
  const m = creeazaMagazin(r.transport, c);
  const opreste = m.abonare(() => {});
  await gol();
  const prima = m.comenzi.stergeRegula("r1");
  await gol();
  assert.deepEqual(m.stare().reguliInZbor, ["r1"]);
  opreste();
  const opreste2 = m.abonare(() => {});
  await gol();
  assert.deepEqual(m.stare().reguliInZbor, ["r1"]);
  assert.deepEqual(await m.comenzi.stergeRegula("r1"), { ok: false, mesaj: "", anulat: true });
  assert.equal(r.cereri.filter((x) => x.startsWith("DELETE")).length, 1);
  raspunde({ ok: true });
  assert.deepEqual(await prima, { ok: true });
  assert.deepEqual(m.stare().reguliInZbor, []);
  assert.equal(m.stare().reguli.length, 0);
  opreste2();
});

// --- Runda 2 ---

test("F2: o comandă eșuată poartă revizia deciziei de atunci, ca mesajul să plece când vine una mai nouă", async () => {
  const c = ceas();
  const r = retea();
  const m = creeazaMagazin(r.transport, c);
  const zbor = creeazaZbor();
  const opreste = m.abonare(() => {});
  await gol();
  r.pe()!.deschis();
  await gol();
  r.comanda = () => ({ ok: false, cod: "timp", text: "Serverul nu a răspuns la timp. Încearcă din nou." });
  const rasp = await zbor.ruleaza("d1", "accepta", () => m.comenzi.accepta("d1"));
  assert.deepEqual(rasp, { ok: false, mesaj: "Serverul nu a răspuns la timp. Încearcă din nou.", revizie: 10 });
  const d10 = m.stare().decizii[0];
  assert.equal(eroareDecizie(zbor.stare(), d10), "Serverul nu a răspuns la timp. Încearcă din nou.");
  // Serverul face acceptul mai târziu; decizia vine pe flux cu o revizie nouă: mesajul nu mai stă lângă ea.
  r.pe()!.mesaj("decision", { ...deciziaApi(11, "applied"), id: "d1" });
  await gol();
  const d11 = m.stare().decizii.find((d) => d.id === "d1")!;
  assert.equal(d11.revizie, 11);
  assert.equal(eroareDecizie(zbor.stare(), d11), null);
  opreste();
});

test("modul: două cereri în același moment, pleacă una; după răspuns (și după un eșec) paza se ridică", { timeout: 2000 }, async () => {
  const c = ceas();
  const r = retea();
  let raspunde: (x: unknown) => void = () => {};
  r.comanda = () => new Promise((g) => (raspunde = g));
  const m = creeazaMagazin(r.transport, c);
  const opreste = m.abonare(() => {});
  await gol();
  r.cereri.length = 0;
  const a = m.comenzi.schimbaModul("oprit");
  const b = m.comenzi.schimbaModul("autonom");
  assert.deepEqual(await b, { ok: false, mesaj: "", anulat: true });
  await gol();
  assert.deepEqual(r.cereri, ["POST /api/server/agent/mod"]);
  raspunde({ ok: false, cod: "server", text: "Serverul a răspuns cu o eroare. Încearcă din nou." });
  assert.deepEqual(await a, { ok: false, mesaj: "Serverul a răspuns cu o eroare. Încearcă din nou." });
  assert.equal(m.stare().modInZbor, null);
  const d = m.comenzi.schimbaModul("autonom");
  await gol();
  assert.equal(r.cereri.length, 2, "după un eșec, următoarea pleacă");
  raspunde({ ok: true, mod: "autonom", stare: { fel: "activ" } });
  assert.deepEqual(await d, { ok: true });
  opreste();
});

test("regulile: aceeași regulă de două ori în același moment pleacă o dată; alta pleacă alături", { timeout: 2000 }, async () => {
  const c = ceas();
  const r = retea();
  const raspunsuri: ((x: unknown) => void)[] = [];
  r.comanda = () => new Promise((g) => raspunsuri.push(g));
  const m = creeazaMagazin(r.transport, c);
  const opreste = m.abonare(() => {});
  await gol();
  r.cereri.length = 0;
  const a = m.comenzi.stergeRegula("r1");
  const b = m.comenzi.stergeRegula("r1");
  const alta = m.comenzi.stergeRegula("r2");
  assert.deepEqual(await b, { ok: false, mesaj: "", anulat: true });
  await gol();
  assert.deepEqual(r.cereri, ["DELETE /api/server/agent/reguli/r1", "DELETE /api/server/agent/reguli/r2"]);
  assert.deepEqual(m.stare().reguliInZbor, ["r1", "r2"]);
  for (const g of raspunsuri) g({ ok: true });
  assert.deepEqual(await a, { ok: true });
  assert.deepEqual(await alta, { ok: true });
  assert.deepEqual(m.stare().reguliInZbor, []);
  opreste();
});

test("răspunsul modului e mai nou decât o citire pornită înainte: citirea nu întoarce modul vechi", async () => {
  const c = ceas();
  const r = retea();
  const m = creeazaMagazin(r.transport, c);
  const opreste = m.abonare(() => {});
  await gol();
  assert.equal(m.stare().mod, "supravegheat");
  let raspundeCitirea: (x: InstantaneuAgent) => void = () => {};
  r.tablou = () => new Promise((g) => (raspundeCitirea = g));
  await c.treci(BATAIE_MS); // fluxul nu e deschis: bătaia citește tot, iar serverul întârzie
  r.comanda = () => ({ ok: true, mod: "autonom", stare: { fel: "activ" } });
  assert.deepEqual(await m.comenzi.schimbaModul("autonom"), { ok: true });
  assert.equal(m.stare().mod, "autonom");
  raspundeCitirea(instantaneu([decizie("d1", 10)], 10));
  await gol();
  assert.equal(m.stare().mod, "autonom", "citirea de dinainte are modul vechi");
  opreste();
});

test("o citire adunată cât alta era pe drum nu mai pleacă după ce nimeni nu mai ascultă", async () => {
  const c = ceas();
  const r = retea();
  const m = creeazaMagazin(r.transport, c);
  const opreste = m.abonare(() => {});
  await gol();
  r.pe()!.deschis();
  await gol();
  let raspundeCitirea: (x: InstantaneuAgent) => void = () => {};
  r.tablou = () => new Promise((g) => (raspundeCitirea = g));
  r.pe()!.mesaj("operations_updated", { as_of: "2025-07-12T18:41:01Z", topics: ["gate_staffing"] });
  await gol();
  r.pe()!.mesaj("operations_updated", { as_of: "2025-07-12T18:41:02Z", topics: ["operations"] }); // se adună
  await gol();
  r.cereri.length = 0;
  opreste();
  raspundeCitirea(instantaneu([decizie("d1", 10)], 10));
  await gol();
  await c.treci(RAR_MS);
  assert.deepEqual(r.cereri.filter((x) => x.startsWith("tablou")), [], "citirea adunată nu pleacă");
});

test("o listă cu aceeași revizie ca cea știută nu e o golire: o decizie venită pe flux, mai nouă, rămâne", async () => {
  const c = ceas();
  const r = retea();
  r.tablou = () => instantaneu([decizie("d1", 40), decizie("d2", 51, "aplicata", 40)], 51);
  r.dupa = () => {
    throw new Error("rețea"); // punerea la zi nu reușește: revizia știută rămâne a listei (51)
  };
  const m = creeazaMagazin(r.transport, c);
  const opreste = m.abonare(() => {});
  await gol();
  r.pe()!.deschis();
  await gol();
  r.pe()!.mesaj("decision", deciziaApi(52)); // pe flux, o decizie mai nouă decât lista
  await gol();
  assert.ok(m.stare().decizii.some((d) => d.id === ID_API));
  r.pe()!.inchis();
  await c.treci(BATAIE_MS); // lista vine din nou, tot la revizia 51
  assert.ok(m.stare().decizii.some((d) => d.id === ID_API), "nu e o golire: decizia de pe flux rămâne");
  assert.deepEqual(stari(m.stare()).filter((x) => x.startsWith("d")), ["d2@51:aplicata", "d1@40:propusa"]);
  opreste();
});
