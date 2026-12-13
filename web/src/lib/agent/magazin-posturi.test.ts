import assert from "node:assert/strict";
import { test } from "node:test";
import { BATAIE_MS, RAR_MS, type ParteCeruta, type Transport, creeazaMagazin } from "./magazin.ts";
import type { InstantaneuAgent, Parte, PosturiServer } from "./tipuri";

// Partea `posturi` a magazinului: personalul din tabloul operațional, citit ca porțile și scorul.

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

const POSTURI = (lipsa: number): PosturiServer => ({
  stare: { fel: "ok" },
  laMs: Date.UTC(2025, 6, 12, 18, 42),
  simulat: true,
  posturi: [{ loc: { fel: "poarta", id: "poarta-vest", nume: "Acces rapid Vest" }, necesar: 3, prezenti: 1, peDrum: 0, fixati: 0, lipsa, gravitate: 0.7, peRoluri: [] }],
  rezerva: [{ rol: "paza", total: 6, liberi: 2, fixati: 0 }],
  necitite: 0,
});

const lipsa = (p: Parte<PosturiServer> | null) => (p?.ok ? p.date.posturi[0].lipsa : null);

/** O rețea de test: `posturi` spune ce răspunde partea; restul părților cerute vin goale și reușite. */
function retea() {
  const cereri: string[] = [];
  let pe: Parameters<Transport["flux"]>[0] | null = null;
  const r = {
    cereri,
    posturi: { ok: true, date: POSTURI(2) } as Parte<PosturiServer>,
    arunca: false,
    pe: () => pe,
    transport: {
      async citeste(parti: ParteCeruta[] | null) {
        cereri.push(`tablou ${parti?.join(",") ?? "toate"}`);
        if (r.arunca) throw new Error("HTTP 502");
        const vrea = (p: ParteCeruta) => parti === null || parti.includes(p);
        const inst: InstantaneuAgent = { ceas: { acumMs: Date.UTC(2025, 6, 12, 18, 42), viteza: 1, merge: true }, simulat: true };
        if (vrea("agent")) inst.agent = { ok: true, date: { mod: "supravegheat", stare: { fel: "activ" } } };
        if (vrea("decizii")) inst.decizii = { ok: true, date: { decizii: [], revizie: 1, necitite: [] } };
        if (vrea("porti")) inst.porti = { ok: true, date: [] };
        if (vrea("scor")) inst.scor = { ok: true, date: null };
        if (vrea("reguli")) inst.reguli = { ok: true, date: [] };
        if (vrea("posturi")) inst.posturi = r.posturi;
        return inst;
      },
      async citesteDupa(revizie: number) {
        cereri.push(`dupa ${revizie}`);
        return { ok: true as const, decizii: [], revizie, necitite: [] };
      },
      async trimite() {
        return null;
      },
      flux(x: Parameters<Transport["flux"]>[0]) {
        pe = x;
        cereri.push("flux");
        return () => {
          pe = null;
        };
      },
    } satisfies Transport,
  };
  return r;
}

test("magazinul întreg citește și personalul, odată cu tot tabloul", async () => {
  const c = ceas();
  const r = retea();
  const m = creeazaMagazin(r.transport, c);
  assert.equal(m.stare().posturi, null, "înainte de prima citire: necitit, nu zero");
  const opreste = m.abonare(() => {});
  await gol();
  assert.equal(r.cereri[0], "tablou toate");
  assert.deepEqual(m.stare().posturi, { ok: true, date: POSTURI(2) });
  opreste();
});

test("operations_updated cu subiectul operations recitește personalul; gate_staffing nu", async () => {
  const c = ceas();
  const r = retea();
  const m = creeazaMagazin(r.transport, c);
  const opreste = m.abonare(() => {});
  await gol();
  r.pe()!.deschis();
  await gol();
  r.posturi = { ok: true, date: POSTURI(5) };
  r.pe()!.mesaj("operations_updated", { as_of: "2025-07-12T18:43:00Z", topics: ["gate_staffing"] });
  await gol();
  assert.equal(r.cereri.at(-1), "tablou porti");
  assert.equal(lipsa(m.stare().posturi), 2);
  r.pe()!.mesaj("operations_updated", { as_of: "2025-07-12T18:43:00Z", topics: ["operations"] });
  await gol();
  assert.equal(r.cereri.at(-1), "tablou porti,scor,posturi");
  assert.equal(lipsa(m.stare().posturi), 5);
  opreste();
});

test("magazinul angajatului cere doar personalul: fără decizii, mod sau reguli", async () => {
  const c = ceas();
  const r = retea();
  const m = creeazaMagazin(r.transport, c, undefined, ["posturi"]);
  const opreste = m.abonare(() => {});
  await gol();
  assert.deepEqual(r.cereri, ["tablou posturi", "flux"]);
  r.pe()!.deschis();
  await gol();
  // Cu fluxul deschis și totul citit, bătăile nu mai cer nimic; regulile nu se cer niciodată.
  await c.treci(RAR_MS + BATAIE_MS);
  assert.deepEqual(r.cereri, ["tablou posturi", "flux"]);
  r.pe()!.mesaj("operations_updated", { as_of: "2025-07-12T18:43:00Z", topics: ["decisions", "gate_staffing"] });
  await gol();
  assert.deepEqual(r.cereri, ["tablou posturi", "flux"], "deciziile și porțile nu privesc angajatul");
  r.pe()!.mesaj("operations_updated", { as_of: "2025-07-12T18:43:00Z", topics: ["operations"] });
  await gol();
  assert.deepEqual(r.cereri, ["tablou posturi", "flux", "tablou posturi"]);
  // Fără flux, bătaia citește tot ce ține magazinul: doar personalul.
  r.pe()!.inchis();
  await c.treci(BATAIE_MS);
  assert.equal(r.cereri.at(-1), "tablou posturi");
  assert.ok(!r.cereri.some((x) => x.startsWith("dupa")));
  opreste();
});

test("personalul căzut: 5xx sau rețea se reîncearcă la bătaie, 404 abia la 30 s; nimic vechi nu rămâne", async () => {
  const c = ceas();
  const r = retea();
  const m = creeazaMagazin(r.transport, c, undefined, ["posturi"]);
  const opreste = m.abonare(() => {});
  await gol();
  r.pe()!.deschis();
  await gol();
  assert.equal(m.stare().posturi?.ok, true);

  // Serverul răspunde cu o eroare: partea spune asta, cifrele de dinainte pleacă.
  r.posturi = { ok: false, text: "serverul a răspuns cu o eroare" };
  r.pe()!.mesaj("operations_updated", { as_of: "2025-07-12T18:43:00Z", topics: ["operations"] });
  await gol();
  assert.deepEqual(m.stare().posturi, { ok: false, text: "serverul a răspuns cu o eroare" });
  const n = r.cereri.length;
  r.posturi = { ok: true, date: POSTURI(1) };
  await c.treci(BATAIE_MS);
  assert.equal(r.cereri.length, n + 1, "se reîncearcă la prima bătaie");
  assert.equal(m.stare().posturi?.ok, true);

  // Ruta panoului nu răspunde deloc: tot „căzut”, nu neimplementat.
  r.arunca = true;
  r.pe()!.mesaj("operations_updated", { as_of: "2025-07-12T18:44:00Z", topics: ["operations"] });
  await gol();
  assert.equal(m.stare().posturi?.ok, false);
  assert.deepEqual(m.stare().posturi, { ok: false, text: "panoul nu primește date de la server" });
  r.arunca = false;
  await c.treci(BATAIE_MS);
  assert.equal(m.stare().posturi?.ok, true);

  // Serverul fără endpoint (404): se cere din nou abia după 30 s.
  r.posturi = { ok: false, text: "serverul nu are încă aceste date", neimplementat: true };
  r.pe()!.mesaj("operations_updated", { as_of: "2025-07-12T18:45:00Z", topics: ["operations"] });
  await gol();
  const k = r.cereri.length;
  await c.treci(BATAIE_MS * 3);
  assert.equal(r.cereri.length, k, "nicio cerere înainte de 30 s");
  await c.treci(RAR_MS);
  assert.ok(r.cereri.length > k, "după 30 s se cere din nou");
  opreste();
});

test("după o reconectare a fluxului, magazinul angajatului recitește doar personalul", async () => {
  const c = ceas();
  const r = retea();
  const m = creeazaMagazin(r.transport, c, undefined, ["posturi"]);
  const opreste = m.abonare(() => {});
  await gol();
  r.pe()!.deschis();
  await gol();
  const inainte = r.cereri.length;
  r.posturi = { ok: true, date: POSTURI(4) };
  r.pe()!.inchis();
  r.pe()!.deschis();
  await gol();
  await c.treci(BATAIE_MS);
  const dupa = r.cereri.slice(inainte);
  assert.deepEqual(dupa, ["tablou posturi"], "o singură citire, doar a personalului");
  const parti = dupa.flatMap((x) => x.replace(/^tablou /, "").split(","));
  for (const p of ["agent", "decizii", "porti", "scor", "reguli", "toate"]) assert.ok(!parti.includes(p), p);
  assert.ok(!r.cereri.some((x) => x.startsWith("dupa")), "nicio cerere de decizii");
  assert.equal(lipsa(m.stare().posturi), 4);
  opreste();
});

test("magazinul întreg, după o reconectare, recitește tot tabloul, personalul inclus", async () => {
  const c = ceas();
  const r = retea();
  const m = creeazaMagazin(r.transport, c);
  const opreste = m.abonare(() => {});
  await gol();
  r.pe()!.deschis();
  await gol();
  r.pe()!.inchis();
  r.pe()!.deschis();
  await gol();
  assert.ok(r.cereri.filter((x) => x === "tablou toate").length >= 2);
  opreste();
});
