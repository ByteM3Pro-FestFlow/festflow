import assert from "node:assert/strict";
import { test } from "node:test";
import { TABLOU_PROBA } from "./date-test.ts";
import { MAX_DECIZII, TABLOU_GOL, aplica, asteaptaAccept } from "./stare.ts";
import { butoane, eticheta } from "./flux.ts";
import type { Actiune, Decizie, TablouAgent } from "./tipuri.ts";

const actiune = (id: string, stare: Actiune["stare"], extra: Partial<Actiune> = {}): Actiune => ({
  id,
  fel: "muta_angajati",
  text: `Acțiunea ${id}`,
  treapta: "cu_accept",
  stare,
  loc: null,
  sePoateAnula: false,
  ...extra,
});

const decizie = (id: string, actiuni: Actiune[], laOra = "21:30"): Decizie => ({
  id,
  laOra,
  declansator: "Sosiri în creștere",
  rezumat: `Decizia ${id}`,
  motiv: "Lipsesc angajați.",
  dovezi: [],
  actiuni,
  rezultat: null,
  simulat: true,
  fel: "actiune",
});

const tablou = (decizii: Decizie[], extra: Partial<TablouAgent> = {}): TablouAgent => ({
  mod: "autonom",
  stare: { fel: "activ" },
  decizii,
  porti: [],
  scor: null,
  reguli: [
    { id: "r1", text: "Berăria Nibiru rămâne cu cel puțin 3 angajați.", sursa: "panou" },
    { id: "r2", text: "Notificările pleacă doar după accept.", sursa: "panou" },
  ],
  oraSerii: "21:40",
  ceas: null,
  simulat: true,
  faraDate: {},
  deciziiTaiate: false,
  necitite: [],
  modInZbor: null,
  reguliInZbor: [],
  posturi: null,
  cerePin: true,
  ...extra,
});

const baza = () =>
  tablou([
    decizie("d1", [actiune("a1", "propusa", { expiraLaMs: Date.UTC(2025, 6, 12, 18, 46) }), actiune("a2", "aplicata", { aplicataLa: "21:20", sePoateAnula: true })]),
    decizie("d2", [actiune("a3", "in_executie")]),
    decizie("d3", [actiune("a4", "aplicata", { aplicataLa: "21:10", sePoateAnula: true }), actiune("a5", "aplicata", { aplicataLa: "21:10" })]),
    decizie("d4", [actiune("a6", "refuzata", { motivRefuz: "Limita de 4 angajați." })]),
  ]);

const stari = (t: TablouAgent, id: string) => t.decizii.find((d) => d.id === id)!.actiuni.map((a) => a.stare);

test("acceptul trece fiecare acțiune propusă a deciziei în execuție, iar restul rămân", () => {
  const t = aplica(baza(), { fel: "accepta", decizieId: "d1" });
  assert.deepEqual(stari(t, "d1"), ["in_executie", "aplicata"]);
  const a1 = t.decizii[0].actiuni[0];
  assert.equal(a1.expiraLaMs, undefined, "termenul de expirare ține doar de propunere");
});

test("acceptul nu atinge celelalte decizii", () => {
  const inainte = baza();
  const t = aplica(inainte, { fel: "accepta", decizieId: "d1" });
  assert.equal(t.decizii[1], inainte.decizii[1]);
  assert.equal(t.decizii[2], inainte.decizii[2]);
});

test("executarea trece acțiunile în execuție în aplicate, la ora serii; dacă se pot anula spune doar serverul", () => {
  const t = aplica(baza(), { fel: "executata", decizieId: "d2" });
  assert.deepEqual(t.decizii[1].actiuni[0], actiune("a3", "aplicata", { aplicataLa: "21:40", sePoateAnula: false }));
  const anulabila = tablou([decizie("m", [actiune("m-a", "in_executie", { sePoateAnula: true })])]);
  assert.equal(aplica(anulabila, { fel: "executata", decizieId: "m" }).decizii[0].actiuni[0].sePoateAnula, true);
});

test("problema 330: notificarea acceptată din datele de test nu primește „Anulează”", () => {
  const id = "d-2140-notificare-vest";
  const acceptat = aplica(aplica(TABLOU_PROBA, { fel: "accepta", decizieId: id }), { fel: "executata", decizieId: id });
  const d = acceptat.decizii.find((x) => x.id === id)!;
  assert.equal(d.actiuni[0].stare, "aplicata");
  assert.equal(d.actiuni[0].sePoateAnula, false);
  assert.equal(butoane(d).anuleaza, false);
});

test("respingerea trece acțiunile propuse în respinse", () => {
  const t = aplica(baza(), { fel: "respinge", decizieId: "d1" });
  assert.deepEqual(stari(t, "d1"), ["respinsa", "aplicata"]);
  assert.equal(t.decizii[0].actiuni[0].expiraLaMs, undefined);
});

test("anularea trece în anulare doar acțiunile aplicate care se pot anula", () => {
  const t = aplica(baza(), { fel: "anuleaza", decizieId: "d3" });
  assert.deepEqual(stari(t, "d3"), ["in_anulare", "aplicata"]);
  const [a4] = t.decizii[2].actiuni;
  assert.equal(a4.aplicataLa, "21:10", "ora la care fusese aplicată rămâne");
});

test("o anulare reușită trece acțiunile în anulare în anulate, iar acestea nu se mai anulează", () => {
  const t = aplica(aplica(baza(), { fel: "anuleaza", decizieId: "d3" }), { fel: "anulata", decizieId: "d3" });
  assert.deepEqual(stari(t, "d3"), ["anulata", "aplicata"]);
  const [a4] = t.decizii[2].actiuni;
  assert.equal(a4.sePoateAnula, false);
  assert.equal(a4.aplicataLa, "21:10");
  assert.equal(aplica(t, { fel: "anulata", decizieId: "d3" }), t, "a doua oară nu schimbă nimic");
  assert.equal(aplica(t, { fel: "anulare_refuzata", decizieId: "d3", text: "Nu." }), t, "nici un refuz după ce s-a anulat");
});

test("o anulare refuzată întoarce acțiunile la aplicate, cu motivul refuzului", () => {
  const inAnulare = aplica(baza(), { fel: "anuleaza", decizieId: "d3" });
  const t = aplica(inAnulare, { fel: "anulare_refuzata", decizieId: "d3", text: "Angajații sunt deja la post." });
  assert.deepEqual(stari(t, "d3"), ["aplicata", "aplicata"]);
  const [a4, a5] = t.decizii[2].actiuni;
  assert.equal(a4.anulareRefuzata, "Angajații sunt deja la post.");
  assert.equal(a4.sePoateAnula, true, "serverul spune dacă se mai poate anula; aici nu s-a schimbat");
  assert.equal(a5, inAnulare.decizii[2].actiuni[1], "acțiunea care nu era în anulare rămâne neatinsă");
  assert.equal(aplica(t, { fel: "anulare_refuzata", decizieId: "d3", text: "Nu." }), t, "al doilea refuz nu schimbă nimic");
  assert.equal(aplica(t, { fel: "anulata", decizieId: "d3" }), t, "nici o confirmare după refuz");
  // O nouă anulare șterge motivul vechi.
  const iar = aplica(t, { fel: "anuleaza", decizieId: "d3" });
  assert.equal(iar.decizii[2].actiuni[0].stare, "in_anulare");
  assert.equal(iar.decizii[2].actiuni[0].anulareRefuzata, undefined);
});

test("un eveniment care nu se potrivește întoarce același obiect", () => {
  const t = baza();
  const nimic = [
    aplica(t, { fel: "accepta", decizieId: "d2" }),
    aplica(t, { fel: "accepta", decizieId: "necunoscuta" }),
    aplica(t, { fel: "respinge", decizieId: "d4" }),
    aplica(t, { fel: "anuleaza", decizieId: "d2" }),
    aplica(t, { fel: "anuleaza", decizieId: "d4" }),
    aplica(t, { fel: "anuleaza", decizieId: "necunoscuta" }),
    aplica(t, { fel: "executata", decizieId: "d1" }),
    aplica(t, { fel: "executata", decizieId: "necunoscuta" }),
    aplica(t, { fel: "anulata", decizieId: "d3" }),
    aplica(t, { fel: "anulata", decizieId: "necunoscuta" }),
    aplica(t, { fel: "anulare_refuzata", decizieId: "d3", text: "Nu." }),
    aplica(t, { fel: "anulare_refuzata", decizieId: "d1", text: "Nu." }),
    aplica(t, { fel: "anulare_refuzata", decizieId: "necunoscuta", text: "Nu." }),
    aplica(t, { fel: "sterge_regula", id: "necunoscuta" }),
    aplica(t, { fel: "mod", mod: "autonom" }),
  ];
  for (const [i, x] of nimic.entries()) assert.equal(x, t, `evenimentul ${i}`);
});

test("același eveniment de două ori se aplică o singură dată", () => {
  for (const ev of [
    { fel: "accepta", decizieId: "d1" },
    { fel: "respinge", decizieId: "d1" },
    { fel: "anuleaza", decizieId: "d3" },
    { fel: "executata", decizieId: "d2" },
    { fel: "mod", mod: "oprit" },
    { fel: "sterge_regula", id: "r1" },
  ] as const) {
    const o = aplica(baza(), ev);
    assert.equal(aplica(o, ev), o, ev.fel);
  }
});

test("un al doilea accept cât primul e în execuție nu aplică de două ori", () => {
  const acceptat = aplica(baza(), { fel: "accepta", decizieId: "d1" });
  assert.equal(aplica(acceptat, { fel: "accepta", decizieId: "d1" }), acceptat);
  const executat = aplica(acceptat, { fel: "executata", decizieId: "d1" });
  assert.equal(aplica(executat, { fel: "accepta", decizieId: "d1" }), executat);
  assert.equal(aplica(executat, { fel: "executata", decizieId: "d1" }), executat);
  assert.deepEqual(stari(executat, "d1"), ["aplicata", "aplicata"]);
});

test("modul oprit oprește agentul", () => {
  const t = aplica(baza(), { fel: "mod", mod: "oprit" });
  assert.equal(t.mod, "oprit");
  assert.deepEqual(t.stare, { fel: "oprit" });
});

test("modurile supravegheat și autonom îl pornesc", () => {
  const oprit = tablou([], { mod: "oprit", stare: { fel: "oprit" } });
  for (const mod of ["supravegheat", "autonom"] as const) {
    const t = aplica(oprit, { fel: "mod", mod });
    assert.equal(t.mod, mod);
    assert.deepEqual(t.stare, { fel: "activ" });
  }
});

test("pauza rămâne când modul trece între supravegheat și autonom", () => {
  const pauza = { fel: "pauza", motiv: "api", text: "API-ul nu răspunde.", din: "21:35" } as const;
  const t = aplica(tablou([], { stare: pauza }), { fel: "mod", mod: "supravegheat" });
  assert.equal(t.mod, "supravegheat");
  assert.deepEqual(t.stare, pauza);
});

test("modul unui agent indisponibil nu se schimbă", () => {
  const indisponibil = tablou([], { mod: "oprit", stare: { fel: "indisponibil", text: "lipsește cheia API" } });
  for (const mod of ["oprit", "supravegheat", "autonom"] as const) assert.equal(aplica(indisponibil, { fel: "mod", mod }), indisponibil);
});

test("ștergerea unei reguli o scoate din listă", () => {
  const t = aplica(baza(), { fel: "sterge_regula", id: "r1" });
  assert.deepEqual(
    t.reguli.map((r) => r.id),
    ["r2"],
  );
});

test("o decizie nouă intră prima", () => {
  const noua = decizie("d9", [actiune("a9", "propusa")], "21:41");
  const t = aplica(baza(), { fel: "decizie_noua", decizie: noua });
  assert.deepEqual(
    t.decizii.map((d) => d.id),
    ["d9", "d1", "d2", "d3", "d4"],
  );
});

test("o decizie cu un id deja prezent o înlocuiește pe cea veche, pe loc", () => {
  const noua = decizie("d3", [actiune("a4", "anulata", { aplicataLa: "21:10" })]);
  const t = aplica(baza(), { fel: "decizie_noua", decizie: noua });
  assert.deepEqual(
    t.decizii.map((d) => d.id),
    ["d1", "d2", "d3", "d4"],
  );
  assert.equal(t.decizii[2], noua);
  assert.equal(aplica(t, { fel: "decizie_noua", decizie: noua }), t, "aceeași decizie, livrată din nou, nu schimbă nimic");
});

test("tabloul primit nu se modifică", () => {
  const t = baza();
  const copie = structuredClone(t);
  aplica(t, { fel: "accepta", decizieId: "d1" });
  aplica(t, { fel: "anuleaza", decizieId: "d3" });
  aplica(t, { fel: "mod", mod: "oprit" });
  assert.deepEqual(t, copie);
});

test("așteaptă acceptul: deciziile cu cel puțin o acțiune propusă", () => {
  const t = tablou([
    decizie("d1", [actiune("a1", "propusa"), actiune("a2", "propusa")]),
    decizie("d2", [actiune("a3", "aplicata"), actiune("a4", "propusa")]),
    decizie("d3", [actiune("a5", "in_executie")]),
  ]);
  assert.equal(asteaptaAccept(t), 2);
  assert.equal(asteaptaAccept(aplica(t, { fel: "accepta", decizieId: "d1" })), 1);
  assert.equal(asteaptaAccept(tablou([])), 0);
});

test("așteaptă acceptul în datele de probă: o decizie, apoi niciuna după accept", () => {
  const propuse = TABLOU_PROBA.decizii.filter((d) => d.actiuni.some((a) => a.stare === "propusa"));
  assert.equal(propuse.length, 1);
  assert.equal(asteaptaAccept(TABLOU_PROBA), 1);
  const acceptat = aplica(TABLOU_PROBA, { fel: "accepta", decizieId: propuse[0].id });
  assert.equal(asteaptaAccept(acceptat), 0);
  const executat = aplica(acceptat, { fel: "executata", decizieId: propuse[0].id });
  assert.ok(executat.decizii.find((d) => d.id === propuse[0].id)!.actiuni.every((a) => a.stare === "aplicata"));
});

// --- Date de la server ---

/** O decizie cu revizie și moment, ca de la server. */
const dinServer = (id: string, revizie: number, minut: number, stare: Actiune["stare"] = "aplicata"): Decizie => ({
  ...decizie(id, [actiune(`${id}-a`, stare)]),
  revizie,
  moment: Date.UTC(2025, 6, 12, 18, minut),
});
const ids = (t: TablouAgent) => t.decizii.map((d) => `${d.id}@${d.revizie}`);

test("o versiune mai veche a unei decizii nu o înlocuiește pe cea mai nouă", () => {
  const t = aplica(TABLOU_GOL, { fel: "decizie_noua", decizie: dinServer("a", 5, 30) });
  assert.equal(aplica(t, { fel: "decizie_noua", decizie: dinServer("a", 4, 30) }), t);
  assert.equal(aplica(t, { fel: "decizie_noua", decizie: dinServer("a", 5, 30) }), t, "aceeași revizie, livrată de două ori");
  assert.deepEqual(ids(aplica(t, { fel: "decizie_noua", decizie: dinServer("a", 6, 30) })), ["a@6"]);
});

test("o decizie sosită mai târziu își ia locul după momentul ei, cele mai noi întâi", () => {
  let t = aplica(TABLOU_GOL, { fel: "decizii_dupa", decizii: [dinServer("b", 2, 40), dinServer("a", 3, 30)] });
  t = aplica(t, { fel: "decizie_noua", decizie: dinServer("c", 4, 35) });
  assert.deepEqual(ids(t), ["b@2", "c@4", "a@3"]);
  t = aplica(t, { fel: "decizie_noua", decizie: dinServer("d", 5, 20) });
  assert.deepEqual(ids(t), ["b@2", "c@4", "a@3", "d@5"]);
});

test("lista citită și fluxul live se suprapun: nimic pierdut, nimic dublat, versiunea mai nouă rămâne", () => {
  // Pe flux au venit: „a” la revizia 12 (după listă) și „x” la 11 (nouă, după listă).
  let t = aplica(TABLOU_GOL, { fel: "decizie_noua", decizie: dinServer("a", 12, 30, "anulata") });
  t = aplica(t, { fel: "decizie_noua", decizie: dinServer("x", 11, 45, "propusa") });
  // O decizie veche, rămasă din altă citire, cu revizie sub cea a listei și care nu mai e în listă.
  t = aplica(t, { fel: "decizie_noua", decizie: dinServer("vechi", 3, 10) });
  // Lista a fost citită la revizia 10: „a” e acolo la 9, „b” la 10.
  const lista = [dinServer("b", 10, 40), dinServer("a", 9, 30)];
  const n = aplica(t, { fel: "instantaneu", inst: { ceas: null, simulat: true, decizii: { ok: true, date: { decizii: lista, revizie: 10, necitite: [] } } } });
  assert.deepEqual(ids(n), ["x@11", "b@10", "a@12"]);
  assert.equal(n.decizii.find((d) => d.id === "a")?.actiuni[0].stare, "anulata");
  // Aceeași listă, din nou: același rezultat.
  assert.deepEqual(ids(aplica(n, { fel: "instantaneu", inst: { ceas: null, simulat: true, decizii: { ok: true, date: { decizii: lista, revizie: 10, necitite: [] } } } })), ids(n));
});

test("golirea serii șterge deciziile; o golire repetată nu schimbă nimic", () => {
  const t = aplica(TABLOU_GOL, { fel: "decizie_noua", decizie: dinServer("a", 1, 30) });
  const g = aplica(t, { fel: "decizii_golite" });
  assert.deepEqual(g.decizii, []);
  assert.equal(aplica(g, { fel: "decizii_golite" }), g);
});

test("starea agentului vine de la server, chiar și în locul uneia indisponibile", () => {
  const t = aplica(TABLOU_GOL, { fel: "stare_agent", mod: "supravegheat", stare: { fel: "activ" } });
  assert.equal(t.mod, "supravegheat");
  assert.deepEqual(t.stare, { fel: "activ" });
  // Comanda „mod” a datelor de probă nu merge cât agentul nu a fost citit.
  assert.equal(aplica(TABLOU_GOL, { fel: "mod", mod: "autonom" }), TABLOU_GOL);
});

test("o citire completă: fiecare parte pe cont propriu, cu „fără date” pentru ce lipsește", () => {
  const porti = TABLOU_PROBA.porti;
  const t = aplica(TABLOU_GOL, {
    fel: "instantaneu",
    inst: {
      ceas: { acumMs: Date.UTC(2025, 6, 12, 18, 41), viteza: 10, merge: true },
      simulat: true,
      agent: { ok: false, text: "serverul nu are încă agentul de operațiuni." },
      decizii: { ok: false, text: "serverul nu are încă aceste date" },
      porti: { ok: true, date: porti },
      scor: { ok: false, text: "serverul nu răspunde" },
      reguli: { ok: true, date: [] },
    },
  });
  assert.equal(t.oraSerii, "21:41");
  assert.equal(t.simulat, true);
  assert.deepEqual(t.stare, { fel: "indisponibil", text: "serverul nu are încă agentul de operațiuni." });
  assert.deepEqual(t.faraDate, { decizii: "serverul nu are încă aceste date", scor: "serverul nu răspunde" });
  assert.equal(t.porti, porti);
  assert.equal(t.scor, null);
  // Porțile cad, scorul revine: fiecare își schimbă doar partea lui.
  const u = aplica(t, { fel: "instantaneu", inst: { ceas: null, simulat: null, porti: { ok: false, text: "x" }, scor: { ok: true, date: TABLOU_PROBA.scor } } });
  assert.deepEqual(u.porti, []);
  assert.deepEqual(u.faraDate, { decizii: "serverul nu are încă aceste date", porti: "x" });
  assert.equal(u.scor, TABLOU_PROBA.scor);
  assert.equal(u.oraSerii, "21:41", "fără ceas, ora rămâne");
  assert.equal(u.stare, t.stare, "partea agentului nu a fost cerută");
});

test("ceasul serii pus la zi: ora din „seara la …” și ceasul termenelor; propunerile nu se schimbă", () => {
  const d = { ...dinServer("p", 1, 40, "propusa"), actiuni: [actiune("p-a", "propusa", { expiraLaMs: Date.UTC(2025, 6, 12, 18, 47) })] };
  const t = aplica(TABLOU_GOL, { fel: "decizie_noua", decizie: d });
  const ceas = { acumMs: Date.UTC(2025, 6, 12, 18, 44), viteza: 24, merge: true };
  const u = aplica(t, { fel: "ceas", ceas });
  assert.equal(u.oraSerii, "21:44");
  assert.deepEqual(u.ceas, ceas);
  assert.equal(u.decizii, t.decizii);
  assert.equal(aplica(u, { fel: "ceas", ceas: { ...ceas } }), u, "același ceas: nimic nou");
  // O citire completă aduce și ea ceasul.
  const v = aplica(u, { fel: "instantaneu", inst: { ceas: { acumMs: Date.UTC(2025, 6, 12, 18, 50), viteza: 1, merge: false }, simulat: null } });
  assert.equal(v.oraSerii, "21:50");
  assert.deepEqual(v.ceas, { acumMs: Date.UTC(2025, 6, 12, 18, 50), viteza: 1, merge: false });
});

test("se păstrează cel mult cele mai noi 200 de decizii, și se știe când s-a tăiat", () => {
  assert.equal(MAX_DECIZII, 200);
  const multe = Array.from({ length: 205 }, (_, i) => dinServer(`d${i}`, i + 1, i));
  let t = TABLOU_GOL;
  for (const d of multe.slice(0, 200)) t = aplica(t, { fel: "decizie_noua", decizie: d });
  assert.equal(t.decizii.length, 200);
  assert.equal(t.deciziiTaiate, false);
  t = aplica(t, { fel: "decizie_noua", decizie: multe[200] });
  assert.equal(t.decizii.length, 200);
  assert.equal(t.deciziiTaiate, true);
  assert.equal(t.decizii[0].id, "d200", "cea mai nouă rămâne");
  assert.ok(!t.decizii.some((d) => d.id === "d0"), "cea mai veche pleacă");
  // O decizie mai veche decât toate cele păstrate nu mai intră.
  const u = aplica(t, { fel: "decizii_dupa", decizii: [dinServer("vechi", 300, -5)] });
  assert.equal(u.decizii.length, 200);
  assert.ok(!u.decizii.some((d) => d.id === "vechi"));
  // O citire completă mai scurtă și golirea serii șterg semnul.
  const lista = aplica(t, { fel: "instantaneu", inst: { ceas: null, simulat: null, decizii: { ok: true, date: { decizii: multe.slice(150, 205), revizie: 205, necitite: [] } } } });
  assert.equal(lista.deciziiTaiate, false);
  assert.equal(aplica(t, { fel: "decizii_golite" }).deciziiTaiate, false);
});

test("deciziile pe care panoul nu le-a putut citi se numără, fără dubluri, și ies când vine o versiune bună", () => {
  const t = aplica(TABLOU_GOL, {
    fel: "instantaneu",
    inst: { ceas: null, simulat: null, decizii: { ok: true, date: { decizii: [dinServer("a", 3, 30)], revizie: 5, necitite: ["x", "y"] } } },
  });
  assert.deepEqual(t.necitite, ["x", "y"]);
  const u = aplica(t, { fel: "decizie_necitita", id: "x" });
  assert.equal(u, t, "aceeași decizie stricată, a doua oară");
  const v = aplica(u, { fel: "decizii_dupa", decizii: [], necitite: ["z"] });
  assert.deepEqual(v.necitite, ["x", "y", "z"]);
  const w = aplica(v, { fel: "decizie_noua", decizie: dinServer("y", 9, 31) });
  assert.deepEqual(w.necitite, ["x", "z"]);
  assert.deepEqual(aplica(w, { fel: "decizii_golite" }).necitite, []);
});

test("o decizie pe care serverul nu o mai are rămâne pe ecran, fără butoane, cu textul ei", () => {
  const t = tablou([decizie("d1", [actiune("a1", "propusa")])]);
  const u = aplica(t, { fel: "decizie_negasita", decizieId: "d1" });
  assert.equal(u.decizii.length, 1);
  assert.equal(u.decizii[0].negasita, true);
  assert.deepEqual(butoane(u.decizii[0]), { accepta: false, respinge: false, anuleaza: false });
  assert.deepEqual(eticheta(u.decizii[0]), { text: "Decizia nu mai există pe server.", ton: "eroare" });
  assert.equal(asteaptaAccept(u), 0, "nu mai așteaptă nimic de la om");
  assert.equal(aplica(u, { fel: "decizie_negasita", decizieId: "d1" }), u);
  assert.equal(aplica(u, { fel: "decizie_negasita", decizieId: "nu-exista" }), u);
});

test("o regulă nouă se adaugă la capătul listei, o singură dată", () => {
  const t = tablou([]);
  const r = { id: "r3", text: "Nu lăsa medicul singur.", sursa: "panou" as const };
  const n = aplica(t, { fel: "regula_noua", regula: r });
  assert.deepEqual(n.reguli.map((x) => x.id), ["r1", "r2", "r3"]);
  assert.equal(aplica(n, { fel: "regula_noua", regula: r }), n);
  assert.equal(aplica(n, { fel: "regula_noua", regula: { ...r, text: "alt text" } }), n, "același id nu se dublează");
});

test("citirea spune dacă scrierile cer PIN; fără câmp, rămâne ce se știa", () => {
  assert.equal(TABLOU_GOL.cerePin, null, "până la prima citire nu se știe");
  const fara = aplica(TABLOU_GOL, { fel: "instantaneu", inst: { ceas: null, simulat: null, cerePin: false } });
  assert.equal(fara.cerePin, false);
  const cu = aplica(fara, { fel: "instantaneu", inst: { ceas: null, simulat: null, cerePin: true } });
  assert.equal(cu.cerePin, true);
  assert.equal(aplica(cu, { fel: "instantaneu", inst: { ceas: null, simulat: null } }).cerePin, true);
});

test("„cele mai noi 200”: o citire completă mai lungă taie lista și o spune; o decizie mai veche decât toate, la fel", () => {
  const multe = Array.from({ length: 205 }, (_, i) => dinServer(`d${i}`, i + 1, i));
  const t = aplica(TABLOU_GOL, { fel: "instantaneu", inst: { ceas: null, simulat: null, decizii: { ok: true, date: { decizii: multe, revizie: 205, necitite: [] } } } });
  assert.equal(t.decizii.length, 200);
  assert.equal(t.deciziiTaiate, true);
  assert.equal(t.decizii[0].id, "d204");
  // Exact 200: nu s-a tăiat nimic; una mai veche decât toate nu intră, dar lista spune că s-a tăiat.
  let u = TABLOU_GOL;
  for (const d of multe.slice(5, 205)) u = aplica(u, { fel: "decizie_noua", decizie: d });
  assert.equal(u.deciziiTaiate, false);
  const v = aplica(u, { fel: "decizie_noua", decizie: dinServer("foarte-veche", 999, -10) });
  assert.equal(v.decizii.length, 200);
  assert.ok(!v.decizii.some((d) => d.id === "foarte-veche"));
  assert.equal(v.deciziiTaiate, true);
  // Punerea la zi peste 200 taie și ea.
  const w = aplica(u, { fel: "decizii_dupa", decizii: [dinServer("noua", 300, 400)] });
  assert.equal(w.decizii.length, 200);
  assert.equal(w.deciziiTaiate, true);
  assert.equal(w.decizii[0].id, "noua");
});
