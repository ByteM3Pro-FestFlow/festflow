import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { test } from "node:test";
import type { components } from "../api/schema";
import {
  ceasDinApi,
  decizieDinApi,
  deciziiDinApi,
  mesajDinApi,
  portiDinApi,
  reguliDinApi,
  regulaDinApi,
  scorDinApi,
  stareAgentDinApi,
  STARE_NECUNOSCUTA_AGENT,
  SURSA_NECUNOSCUTA,
} from "./din-api.ts";
import { AMPRENTE, LISTA_DECIZII, NECESAR_PORTI, OPERATIUNI, REGULI, STARE_AGENT } from "./din-api.exemple.ts";
import { chipuri, etichetaSimulat, eticheta, randuriRezultat } from "./flux.ts";
import { randuri as randuriScor } from "./scor.ts";
import type { Decizie } from "./tipuri";

type S = components["schemas"];
type DecizieApi = S["Decision"];
type ActiuneApi = S["DecisionAction"];

const ms = (ts: string) => Date.parse(ts);
const CTX = {};
const copie = <T>(x: T): T => structuredClone(x);
const DECIZIE = LISTA_DECIZII.decisions[0];

const decizie = (x: unknown, ctx: Parameters<typeof decizieDinApi>[1] = CTX): Decizie => {
  const m = decizieDinApi(x, ctx);
  assert.ok(m.ok, m.ok ? "" : m.eroare);
  return m.valoare;
};

/** Decizia din exemplu, cu o singură acțiune schimbată. */
const cuActiune = (schimbari: Partial<ActiuneApi>, d: Partial<DecizieApi> = {}): DecizieApi => {
  const x = copie(DECIZIE);
  Object.assign(x.actions[0], schimbari);
  return { ...x, ...d };
};

test("exemplele copiate sunt încă în contract", () => {
  const contract = readFileSync(join(import.meta.dirname, "../../../../contracts/openapi.yaml"), "utf8");
  for (const a of AMPRENTE) assert.ok(contract.includes(a), a);
});

// --- Ceasul și starea agentului ---

test("ceasul serii: ora de acum, viteza și dacă merge", () => {
  assert.deepEqual(ceasDinApi({ mode: "simulated", running: true, speed: 10, now: "2025-07-12T18:41:00Z" }), {
    ok: true,
    valoare: { acumMs: ms("2025-07-12T18:41:00Z"), viteza: 10, merge: true },
  });
  assert.equal(ceasDinApi({ now: "nu e o oră", speed: 1, running: true }).ok, false);
});

test("starea agentului din exemplul contractului: autonom și activ", () => {
  assert.deepEqual(stareAgentDinApi(STARE_AGENT), { ok: true, valoare: { mod: "autonom", stare: { fel: "activ" } } });
});

test("cele trei moduri și stările off, paused și o stare nouă", () => {
  const s = (x: Partial<S["AgentState"]>) => stareAgentDinApi({ ...STARE_AGENT, ...x });
  assert.deepEqual(s({ mode: "off", status: "off" }), { ok: true, valoare: { mod: "oprit", stare: { fel: "oprit" } } });
  assert.deepEqual(s({ mode: "supervised" }), { ok: true, valoare: { mod: "supravegheat", stare: { fel: "activ" } } });
  assert.deepEqual(s({ status: "paused", paused_reason: { code: "model_unavailable", message: "Modelul nu răspunde." } }), {
    ok: true,
    valoare: { mod: "autonom", stare: { fel: "pauza", motiv: "api", text: "Modelul nu răspunde." } },
  });
  assert.deepEqual(s({ status: "paused", paused_reason: { code: "no_operations_data", message: "Tabloul operațional lipsește." } }), {
    ok: true,
    valoare: { mod: "autonom", stare: { fel: "pauza", motiv: "necunoscut", text: "Tabloul operațional lipsește." } },
  });
  // Fără motiv, pauza tot se arată, cu un text neutru.
  const fara = s({ status: "paused" });
  assert.ok(fara.ok && fara.valoare.stare.fel === "pauza" && fara.valoare.stare.motiv === "necunoscut");
  // O stare nouă nu aruncă.
  assert.deepEqual(s({ status: "sleeping" as "off" }), {
    ok: true,
    valoare: { mod: "autonom", stare: { fel: "pauza", motiv: "necunoscut", text: STARE_NECUNOSCUTA_AGENT } },
  });
});

test("agentul neconfigurat este indisponibil; un mod necunoscut la fel, cu textul lui", () => {
  assert.deepEqual(stareAgentDinApi({ ...STARE_AGENT, available: false, status: "off" }), {
    ok: true,
    valoare: { mod: "autonom", stare: { fel: "indisponibil", text: "agentul nu este configurat pe server." } },
  });
  const m = stareAgentDinApi({ ...STARE_AGENT, mode: "turbo" });
  assert.ok(m.ok && m.valoare.stare.fel === "indisponibil" && m.valoare.mod === "oprit");
  assert.match(m.ok && m.valoare.stare.fel === "indisponibil" ? m.valoare.stare.text : "", /turbo/);
});

test("o stare a agentului fără forma contractului este o eroare, nu o stare pe jumătate", () => {
  for (const x of [null, "running", {}, { mode: "off", status: "off" }, { mode: 1, status: "off", available: true }])
    assert.equal(stareAgentDinApi(x).ok, false, JSON.stringify(x));
});

// --- Decizii ---

test("decizia din exemplul contractului, întreagă", () => {
  assert.deepEqual(decizie(DECIZIE), {
    id: "6b1f0c52-7d3e-4a2b-9c41-0e5f8a7d2b90",
    laOra: "21:30",
    declansator: "Lipsesc angajați la poartă · Acces rapid Vest",
    rezumat: "Mut 2 angajați de la Poarta Arenei la Acces rapid Vest.",
    motiv: DECIZIE.reasoning,
    dovezi: [
      { eticheta: "Sosiri în 15 minute", cifra: { fel: "valoare", n: 1612 }, unitate: "oameni", laOra: "21:30", sursa: "Necesarul pe porți", vizitatori: true },
      { eticheta: "Angajați lipsă", cifra: { fel: "valoare", n: 2 }, unitate: "angajați lipsă", laOra: "21:30", sursa: "Necesarul pe porți", vizitatori: false },
    ],
    actiuni: [
      {
        id: "0d9c3a11-5b7e-4f60-8a21-3c4d5e6f7a80",
        fel: "move_staff",
        text: "2 angajați de poartă, de la Poarta Arenei la Acces rapid Vest",
        treapta: "automata",
        stare: "aplicata",
        // Comanda numește doar id-ul porții; numele vine din locurile deciziei.
        loc: { fel: "poarta", id: "poarta-vest", nume: "Acces rapid Vest" },
        aplicataLa: "21:30",
        sePoateAnula: true,
        mutare: { n: 2, deLa: { fel: "poarta", id: "poarta-arena", nume: "poarta-arena" }, la: { fel: "poarta", id: "poarta-vest", nume: "Acces rapid Vest" } },
      },
    ],
    rezultat: {
      masuratLa: "21:40",
      randuri: [
        { eticheta: "Așteptare la poartă", inainte: { fel: "valoare", n: 144 }, dupa: { fel: "valoare", n: 95 }, unitate: "s", maiBine: "scade", vizitatori: false },
      ],
    },
    simulat: true,
    fel: "actiune",
    revizie: 42,
    moment: ms("2025-07-12T18:30:30Z"),
  });
});

test("numele unui loc pe care decizia nu îl numește vine din harta comună", () => {
  const harta = (fel: string, id: string) => (fel === "poarta" && id === "poarta-arena" ? "Poarta Arenei" : undefined);
  const d = decizie(DECIZIE, { ...CTX, numeLoc: harta });
  assert.deepEqual(d.actiuni[0].mutare?.deLa, { fel: "poarta", id: "poarta-arena", nume: "Poarta Arenei" });
});

test("fiecare stare a unei acțiuni din contract, plus una nouă", () => {
  const asteptat = {
    proposed: "propusa",
    executing: "in_executie",
    applied: "aplicata",
    undoing: "in_anulare",
    undone: "anulata",
    refused: "refuzata",
    failed: "esuata",
    rejected: "respinsa",
    expired: "expirata",
    paused: "necunoscuta",
  } as const;
  for (const [api, vedere] of Object.entries(asteptat)) {
    const d = decizie(cuActiune({ status: api as ActiuneApi["status"] }));
    assert.equal(d.actiuni[0].stare, vedere, api);
  }
  // Starea necunoscută are o etichetă neutră și nu cere nimic omului.
  assert.deepEqual(eticheta(decizie(cuActiune({ status: "paused" as "applied" }))), { text: "Stare necunoscută", ton: "discret" });
});

test("ora aplicării apare doar la aplicată, în anulare și anulată", () => {
  for (const status of ["applied", "undoing", "undone"] as const) assert.equal(decizie(cuActiune({ status })).actiuni[0].aplicataLa, "21:30");
  for (const status of ["executing", "failed"] as const) assert.equal(decizie(cuActiune({ status })).actiuni[0].aplicataLa, undefined);
});

test("o propunere: treapta și momentul expirării pe ceasul serii; eticheta spune ora", () => {
  const x = cuActiune({ status: "proposed", autonomy: "needs_acceptance", expires_at: "2025-07-12T18:47:00Z", applied_at: undefined, undoable: false });
  const a = decizie(x).actiuni[0];
  assert.equal(a.treapta, "cu_accept");
  assert.equal(a.expiraLaMs, ms("2025-07-12T18:47:00Z"));
  assert.equal(eticheta(decizie(x)).detaliu, "expiră la 21:47");
  assert.equal(eticheta(decizie(x), { acumMs: ms("2025-07-12T18:41:00Z"), viteza: 72, merge: true }).detaliu, "expiră la 21:47 · în circa 5 s");
  // Termenul apare doar la o propunere.
  assert.equal(decizie(cuActiune({ status: "rejected", expires_at: "2025-07-12T18:47:00Z" })).actiuni[0].expiraLaMs, undefined);
});

test("o propunere expirată: eticheta spune că nu a fost acceptată la timp", () => {
  const d = decizie(cuActiune({ status: "expired", applied_at: undefined, undoable: false }));
  assert.equal(d.actiuni[0].stare, "expirata");
  assert.equal(d.actiuni[0].expiraLaMs, undefined);
  assert.equal(eticheta(d).text, "Expirată: nu a fost acceptată la timp");
});

test("refuzul spune cine l-a dat: limitele din cod sau simulatorul; respingerea omului nu are motiv", () => {
  const limita = decizie(
    cuActiune({ status: "refused", refusal: { by: "guardrail", code: "min_staff_at_post", message: "La Poarta Arenei rămâne cel puțin un angajat." } }),
  );
  assert.equal(limita.actiuni[0].motivRefuz, "La Poarta Arenei rămâne cel puțin un angajat (limitele din cod)");
  assert.equal(eticheta(limita).text, "Refuzată: La Poarta Arenei rămâne cel puțin un angajat (limitele din cod)");
  const sim = decizie(cuActiune({ status: "refused", refusal: { by: "simulator", code: "no_staff_available", message: "Nu sunt destui oameni liberi" } }));
  assert.equal(sim.actiuni[0].motivRefuz, "Nu sunt destui oameni liberi (simulatorul)");
  // Un refuzător nou și un cod nou se arată tot, doar cu mesajul.
  const nou = decizie(cuActiune({ status: "refused", refusal: { by: "operator" as "simulator", code: "cod_nou", message: "Altceva." } }));
  assert.equal(nou.actiuni[0].motivRefuz, "Altceva");
  // Fără motiv: doar „Refuzată”.
  assert.equal(eticheta(decizie(cuActiune({ status: "refused" }))).text, "Refuzată");
  const om = decizie(cuActiune({ status: "rejected", refusal: undefined }));
  assert.equal(om.actiuni[0].motivRefuz, undefined);
  assert.equal(eticheta(om).text, "Respinsă");
});

test("anularea: `undoable` vine de la server, iar o anulare refuzată își păstrează motivul", () => {
  assert.equal(decizie(cuActiune({ undoable: false })).actiuni[0].sePoateAnula, false);
  const refuz = decizie(cuActiune({ undo_refusal: { code: "no_result", message: "Simulatorul nu a răspuns la timp." } }));
  assert.equal(refuz.actiuni[0].anulareRefuzata, "Simulatorul nu a răspuns la timp.");
  assert.equal(refuz.actiuni[0].sePoateAnula, true);
  // La o acțiune anulată, refuzul vechi nu mai contează.
  assert.equal(decizie(cuActiune({ status: "undone", undo_refusal: { code: "no_result", message: "x" } })).actiuni[0].anulareRefuzata, undefined);
});

test("o întrebare și o decizie fără acțiune; `noted` la nivel de decizie înseamnă fără acțiuni", () => {
  const q = decizie({ ...copie(DECIZIE), kind: "question", status: "noted", actions: [], outcome: undefined, question: "Pot muta 2 oameni de la Arena?" });
  assert.equal(q.fel, "intrebare");
  assert.equal(q.intrebare, "Pot muta 2 oameni de la Arena?");
  assert.deepEqual(q.actiuni, []);
  assert.equal(q.rezultat, null);
  assert.deepEqual(eticheta(q), { text: "Agentul întreabă", ton: "discret" });
  const n = decizie({ ...copie(DECIZIE), kind: "no_action", status: "noted", actions: [], outcome: undefined });
  assert.equal(n.fel, "fara_actiune");
  assert.equal(n.intrebare, undefined);
  // Un fel nou: după ce are.
  assert.equal(decizie({ ...copie(DECIZIE), kind: "plan" as "action" }).fel, "actiune");
  assert.equal(decizie({ ...copie(DECIZIE), kind: "plan" as "action", actions: [] }).fel, "fara_actiune");
});

test("dovezile: o estimare ascunsă, o cifră lipsă, o unitate și o sursă noi", () => {
  const x = copie(DECIZIE);
  x.evidence = [
    { metric: "gate.arriving_15m", label: "Sosiri în 15 minute", unit: "people", estimate: { hidden: true }, source: "approach", as_of: "2025-07-12T18:30:00Z" },
    { metric: "gate.queue", label: "Coadă", unit: "people", source: "queues", as_of: "2025-07-12T18:30:00Z" },
    { metric: "gate.lanes", label: "Culoare", unit: "lanes", value: 3, source: "operations", as_of: "2025-07-12T18:30:00Z" },
    { metric: "gate.load", label: "Încărcare", unit: "ratio", value: 0.84, source: "occupancy", as_of: "2025-07-12T18:30:00Z" },
    { metric: "x.y", label: "Nou", unit: "furlongs" as "count", value: 7, source: "satelit" as "lineup", as_of: "2025-07-12T18:30:00Z" },
  ];
  const [ascuns, lipsa, culoare, raport, nou] = decizie(x).dovezi;
  assert.deepEqual(ascuns.cifra, { fel: "ascuns" });
  assert.equal(ascuns.vizitatori, true);
  assert.equal(ascuns.sursa, "Zonele de apropiere");
  assert.deepEqual(lipsa.cifra, { fel: "lipsa" });
  assert.equal(lipsa.vizitatori, false);
  assert.deepEqual([culoare.unitate, culoare.vizitatori], ["culoare", false]);
  assert.equal(raport.unitate, "raport");
  assert.equal(nou.unitate, undefined);
  assert.equal(nou.sursa, SURSA_NECUNOSCUTA);
  // Ordinea este cea trimisă.
  assert.deepEqual(decizie(x).dovezi.map((d) => d.eticheta), ["Sosiri în 15 minute", "Coadă", "Culoare", "Încărcare", "Nou"]);
});

test("rezultatul: estimările sunt despre vizitatori și pot fi ascunse; `better` lipsă nu dă verdict", () => {
  const x = copie(DECIZIE);
  x.outcome = {
    measured_at: "2025-07-12T18:40:40Z",
    figures: [
      { metric: "gate.queue", label: "Coadă", unit: "people", source: "queues", before_estimate: { hidden: false, people: 180 }, after_estimate: { hidden: true }, better: "lower" },
      { metric: "gate.staff", label: "Angajați", unit: "staff", source: "operations", before: 1, after: 3, better: "higher" },
      { metric: "gate.lanes", label: "Culoare", unit: "lanes", source: "operations", before: 3, after: 4 },
    ],
  };
  const [coada, angajati, culoare] = decizie(x).rezultat!.randuri;
  assert.deepEqual(coada, { eticheta: "Coadă", inainte: { fel: "valoare", n: 180 }, dupa: { fel: "ascuns" }, unitate: "oameni", maiBine: "scade", vizitatori: true });
  assert.equal(angajati.maiBine, "creste");
  assert.equal(angajati.vizitatori, false);
  assert.equal(culoare.maiBine, undefined);
});

test("cifrele cu semn rămân cifre: `gate.gap` negativ se scrie „în plus”, o ocupare care scade păstrează minusul", () => {
  const x = copie(DECIZIE);
  x.evidence = [{ metric: "gate.gap", label: "Angajați lipsă", unit: "staff", value: -2, source: "gate_staffing", as_of: "2025-07-12T18:30:00Z" }];
  x.outcome = {
    measured_at: "2025-07-12T18:40:40Z",
    figures: [
      { metric: "gate.gap", label: "Angajați lipsă", unit: "staff", source: "gate_staffing", before: 2, after: -1, better: "lower" },
      { metric: "zone.occupancy_change", label: "Schimbarea ocupării", unit: "ratio", source: "occupancy", before: 0.1, after: -0.05, better: "lower" },
    ],
  };
  const d = decizie(x);
  assert.deepEqual(d.dovezi[0].cifra, { fel: "valoare", n: -2 });
  assert.equal(d.dovezi[0].unitate, "angajați lipsă");
  assert.equal(chipuri(d)[0].valoare, "2 angajați în plus");
  assert.equal(chipuri(d)[0].angajati, true);
  assert.deepEqual(
    randuriRezultat(d.rezultat!).map((r) => r.text),
    ["Angajați lipsă 2 angajați → 1 angajat în plus, mai bine", "Schimbarea ocupării 10% → −5%, mai bine"],
  );
});

test("o estimare fără `hidden` boolean este ascunsă: nicio cifră nu iese (regula datelor, închis la eroare)", () => {
  const cuEstimare = (estimate: unknown) => {
    const x = copie(DECIZIE);
    x.evidence = [{ metric: "gate.arriving_15m", label: "Sosiri", unit: "people", estimate: estimate as S["Estimate"], source: "arrivals", as_of: "2025-07-12T18:30:00Z" }];
    return decizie(x).dovezi[0].cifra;
  };
  assert.deepEqual(cuEstimare({ hidden: "true", people: 7 }), { fel: "ascuns" });
  assert.deepEqual(cuEstimare({ people: 7 }), { fel: "ascuns" });
  assert.deepEqual(cuEstimare({ hidden: 0, people: 70 }), { fel: "ascuns" });
  assert.deepEqual(cuEstimare({ hidden: false, people: 70 }), { fel: "valoare", n: 70 });
  // La fel la sosirile unei porți.
  const porti = copie(NECESAR_PORTI);
  porti.gates[0].arriving_15m = { people: 7 } as S["Estimate"];
  const m = portiDinApi(porti, OPERATIUNI);
  assert.ok(m.ok);
  assert.deepEqual(m.valoare.porti[0].sosescIn15, { fel: "ascuns" });
});

test("rezultatul: o estimare ascunsă înainte sau după dă „prea puțini” și niciun verdict", () => {
  const x = copie(DECIZIE);
  x.outcome = {
    measured_at: "2025-07-12T18:40:40Z",
    figures: [
      { metric: "gate.queue", label: "Coadă", unit: "people", source: "queues", before_estimate: { hidden: true }, after_estimate: { hidden: false, people: 40 }, better: "lower" },
      { metric: "gate.queue", label: "Coadă", unit: "people", source: "queues", before_estimate: { hidden: false, people: 180 }, after_estimate: { hidden: true }, better: "lower" },
    ],
  };
  const [inainte, dupa] = randuriRezultat(decizie(x).rezultat!);
  assert.deepEqual([inainte.inainte, inainte.dupa, inainte.sens], ["prea puțini", "40 de oameni", null]);
  assert.deepEqual([dupa.inainte, dupa.dupa, dupa.sens], ["180 de oameni", "prea puțini", null]);
});

test("`Decision.simulated` hotărăște eticheta „Date simulate” din inspector", () => {
  assert.equal(etichetaSimulat(decizie({ ...copie(DECIZIE), simulated: true })), "Date simulate");
  assert.equal(etichetaSimulat(decizie({ ...copie(DECIZIE), simulated: false })), null);
});

test("declanșatorul: problemă, incident, verificarea periodică și un fel nou", () => {
  const cu = (trigger: DecizieApi["trigger"]) => decizie({ ...copie(DECIZIE), trigger }).declansator;
  assert.equal(cu({ kind: "incident", incident_id: "incident-3", place: { kind: "incident", id: "incident-3", name: "Urgență medicală" } }), "Incident nou · Urgență medicală");
  assert.equal(cu({ kind: "heartbeat" }), "Verificarea de la 10 minute");
  assert.equal(cu({ kind: "problem" }), "Problemă găsită de detector");
  assert.equal(cu({ kind: "problem", problem_kind: "zone_over_capacity", place: { kind: "zone", id: "arena", name: "Nibiru Arena" } }), "Zonă peste capacitate · Nibiru Arena");
  assert.equal(cu({ kind: "cron" as "heartbeat" }), "Alt declanșator");
});

test("locul fiecărei acțiuni din contract și o acțiune nouă fără loc", () => {
  const locul = (action: ActiuneApi["action"]) => decizie(cuActiune({ action })).actiuni[0].loc;
  assert.deepEqual(locul({ kind: "set_gate_lanes", gate_id: "poarta-vest", lanes: 4 }), { fel: "poarta", id: "poarta-vest", nume: "Acces rapid Vest" });
  assert.deepEqual(locul({ kind: "set_stand_open", poi_id: "cafenea-tanz", open: false }), { fel: "stand", id: "cafenea-tanz", nume: "cafenea-tanz" });
  assert.deepEqual(locul({ kind: "set_zone_closed", zone_id: "arena", closed: true }), { fel: "zona", id: "arena", nume: "arena" });
  assert.deepEqual(locul({ kind: "set_path_closed", path_id: "j-sud--j-arena", closed: true }), { fel: "alee", id: "j-sud--j-arena", nume: "j-sud--j-arena" });
  assert.deepEqual(locul({ kind: "notify_visitors", target: { kind: "gate", id: "poarta-vest" }, message: "x" }), { fel: "poarta", id: "poarta-vest", nume: "Acces rapid Vest" });
  assert.equal(locul({ kind: "release_staff", command_id: "4e2a7b90-1c3d-4e5f-a6b7-c8d9e0f1a2b3" }), null);
  assert.equal(locul({ kind: "set_dispatcher", enabled: false }), null);
  assert.equal(locul({ kind: "teleport" } as unknown as ActiuneApi["action"]), null);
  // Doar mutările de angajați au `mutare`.
  assert.equal(decizie(cuActiune({ action: { kind: "set_gate_lanes", gate_id: "poarta-vest", lanes: 4 } })).actiuni[0].mutare, undefined);
  assert.equal(decizie(cuActiune({ autonomy: "sometimes" as "automatic" })).actiuni[0].treapta, "cu_accept");
});

test("o mutare fără loc de plecare are `deLa: null`", () => {
  const a = decizie(cuActiune({ action: { kind: "move_staff", role: "medical", count: 2, to: { kind: "incident", id: "incident-3" } } })).actiuni[0];
  assert.deepEqual(a.mutare, { n: 2, deLa: null, la: { fel: "incident", id: "incident-3", nume: "incident-3" } });
});

test("`mutare.n` este mereu un număr întreg pozitiv de angajați; altfel mutarea nu are `mutare`", () => {
  const n = (count: number) =>
    decizie(cuActiune({ action: { kind: "move_staff", role: "gate", count, to: { kind: "gate", id: "poarta-vest" } } })).actiuni[0].mutare?.n;
  assert.equal(n(3), 3);
  for (const rau of [0, -2, 2.5, Number.NaN, Number.POSITIVE_INFINITY]) assert.equal(n(rau), undefined, String(rau));
});

test("o decizie fără forma contractului este o eroare; în listă se lasă deoparte și se numără", () => {
  const stricate: unknown[] = [
    null,
    { ...copie(DECIZIE), id: 5 },
    { ...copie(DECIZIE), revision: "42" },
    { ...copie(DECIZIE), decided_at: "ieri" },
    { ...copie(DECIZIE), evidence: [{ label: "fără metric" }] },
    { ...copie(DECIZIE), actions: [{ id: "a" }] },
    { ...copie(DECIZIE), outcome: { figures: [] } },
  ];
  for (const x of stricate) assert.equal(decizieDinApi(x, CTX).ok, false, JSON.stringify(x)?.slice(0, 60));
  const m = deciziiDinApi({ ...LISTA_DECIZII, decisions: [DECIZIE, stricate[1], { ...copie(DECIZIE), id: "rupta", revision: "x" }] }, CTX);
  assert.ok(m.ok);
  assert.equal(m.valoare.decizii.length, 1);
  // Cu id, după id (ca o versiune bună venită mai târziu să o scoată); fără id, după locul din listă.
  assert.deepEqual(m.valoare.necitite, ["?1", "rupta"]);
  assert.equal(m.valoare.revizie, 42);
  assert.equal(deciziiDinApi({ decisions: [] }, CTX).ok, false);
  // Câmpuri opționale `null` nu strică nimic.
  assert.equal(decizieDinApi({ ...copie(DECIZIE), outcome: null, question: null }, CTX).ok, true);
});

// --- Porți ---

test("necesarul pe porți din exemplul contractului", () => {
  const m = portiDinApi(NECESAR_PORTI, OPERATIUNI);
  assert.ok(m.ok);
  assert.equal(m.valoare.simulat, true);
  const [arena, est, vest] = m.valoare.porti;
  assert.deepEqual(vest, {
    id: "poarta-vest",
    nume: "Acces rapid Vest",
    deschisa: true,
    sosescIn15: { fel: "valoare", n: 1612 },
    coada: 180,
    asteptareSec: 144,
    necesari: 3,
    prezenti: 1,
    peDrum: 0,
    lipsa: 2,
    sursa: "impartire",
    laOra: "21:30",
    vechimeSec: 2,
    invechit: false,
  });
  assert.equal(est.lipsa, -1);
  // Poarta din interior: fără sosiri estimate, calculată din intrări și coadă.
  assert.deepEqual(arena.sosescIn15, { fel: "lipsa" });
  assert.equal(arena.sursa, "intrari");
  assert.equal(arena.lipsa, -2);
});

test("porțile fără tablou operațional: nicio cifră care depinde de el, date vechi, fără zero", () => {
  const x = copie(NECESAR_PORTI);
  x.operations_status = "no_data";
  x.arrivals_source = "approach_zones";
  x.gates = [
    { gate_id: "poarta-vest", zone_id: "perimetru", arriving_15m: { hidden: false, people: 1612 }, lanes_needed: 5, inputs: ["arrivals", "approach_zones"] },
    { gate_id: "poarta-est", zone_id: "perimetru", arriving_15m: { hidden: true }, inputs: ["entries"] },
  ];
  const m = portiDinApi(x, { ...OPERATIUNI, status: "no_data", age_seconds: 300 }, (fel, id) => (id === "poarta-est" ? "Acces rapid Est" : undefined));
  assert.ok(m.ok);
  const [vest, est] = m.valoare.porti;
  assert.deepEqual(vest, {
    id: "poarta-vest",
    nume: "poarta-vest",
    deschisa: null,
    sosescIn15: { fel: "valoare", n: 1612 },
    coada: null,
    asteptareSec: null,
    necesari: null,
    prezenti: null,
    peDrum: null,
    lipsa: null,
    sursa: "zone_apropiere",
    laOra: "21:30",
    vechimeSec: 300,
    invechit: true,
  });
  // Numele din hartă; sosirile ascunse; fără `arrivals` în calcul, sursa sunt intrările.
  assert.equal(est.nume, "Acces rapid Est");
  assert.deepEqual(est.sosescIn15, { fel: "ascuns" });
  assert.equal(est.sursa, "intrari");
  // Fără tabloul operațional, vârsta nu se știe.
  const fara = portiDinApi(x, null);
  assert.ok(fara.ok);
  assert.equal(fara.valoare.porti[0].vechimeSec, null);
});

test("un necesar pe porți fără forma contractului este o eroare", () => {
  assert.equal(portiDinApi({ ...NECESAR_PORTI, gates: [{ gate_id: "x" }] }, null).ok, false);
  assert.equal(portiDinApi({ gates: [] }, null).ok, false);
});

// --- Scorul ---

test("scorul din exemplul contractului: rularea de acum și cele două de referință", () => {
  const m = scorDinApi(OPERATIUNI);
  assert.ok(m.ok);
  assert.deepEqual(m.valoare.scor, {
    laOra: "21:29",
    acum: {
      acoperireMedie: 0.95,
      minuteNeacoperite: 12.5,
      asteptareMaxSec: 240,
      minuteCoadaPorti: 310.5,
      incidenteRezolvate: 3,
      incidentePierdute: 0,
      raspunsMediuSec: 95,
      serviti: 2140,
      renuntari: 61,
      intrati: 3900,
      mutari: 14,
    },
    referinte: {
      faraDispecer: {
        acoperireMedie: 0.71,
        minuteNeacoperite: 96,
        asteptareMaxSec: 780,
        minuteCoadaPorti: 2210,
        incidenteRezolvate: 1,
        incidentePierdute: 2,
        // Fără răspuns în rularea fără dispecer: câmpul lipsește, nu e zero.
        raspunsMediuSec: null,
        serviti: 2020,
        renuntari: 140,
        intrati: 3650,
        mutari: 0,
      },
      doarDispecer: {
        acoperireMedie: 0.9,
        minuteNeacoperite: 31,
        asteptareMaxSec: 420,
        minuteCoadaPorti: 905,
        incidenteRezolvate: 3,
        incidentePierdute: 0,
        raspunsMediuSec: 130,
        serviti: 2100,
        renuntari: 88,
        intrati: 3820,
        mutari: 22,
      },
    },
    vechi: false,
  });
});

test("scorul: fără rulări de referință, fără scor, tablou vechi", () => {
  const x = copie(OPERATIUNI);
  delete x.score!.baselines;
  const fara = scorDinApi(x);
  assert.ok(fara.ok && fara.valoare.scor);
  assert.equal(fara.valoare.scor.referinte, null);
  const gol = scorDinApi({ ...OPERATIUNI, score: undefined, as_of: undefined, status: "no_data" });
  assert.deepEqual(gol, { ok: true, valoare: { scor: null, simulat: true } });
  const vechi = scorDinApi({ ...OPERATIUNI, status: "no_data" });
  assert.ok(vechi.ok && vechi.valoare.scor);
  assert.equal(vechi.valoare.scor.vechi, true);
  assert.equal(vechi.valoare.scor.acum?.mutari, 14, "ultimele cifre rămân");
  assert.equal(scorDinApi({ ...OPERATIUNI, score: { live: { coverage_mean: "mult" } } }).ok, false);
  assert.equal(scorDinApi({ score: {} }).ok, false);
});

test("scorul: câmpurile au minim 0 în contract, deci o valoare negativă este „–”, hotărât aici", () => {
  const x = copie(OPERATIUNI);
  x.score!.live.coverage_mean = -0.1;
  x.score!.live.moves = -3;
  x.score!.live.mean_response_seconds = -5;
  const m = scorDinApi(x);
  assert.ok(m.ok && m.valoare.scor?.acum);
  assert.equal(m.valoare.scor.acum.acoperireMedie, null);
  assert.equal(m.valoare.scor.acum.mutari, null);
  assert.equal(m.valoare.scor.acum.raspunsMediuSec, null);
  const acum = randuriScor(m.valoare.scor)!.map((r) => r.valori[0]);
  assert.equal(acum[0], "–", "acoperirea");
  assert.equal(acum[6], "–", "răspunsul mediu");
  assert.equal(acum[10], "–", "mutările");
});

// --- Regulile ---

test("regulile din exemplul contractului", () => {
  assert.deepEqual(reguliDinApi(REGULI), {
    ok: true,
    valoare: [{ id: "91c4e8d2-3a5b-4c6d-8e7f-0a1b2c3d4e5f", text: "Nu lăsa punctul medical sub doi oameni.", sursa: "panou" }],
  });
  assert.equal(reguliDinApi({ policies: "nu" }).ok, false);
});

test("o singură regulă (răspunsul lui addPolicy), cu aceeași formă ca în listă", () => {
  assert.deepEqual(regulaDinApi(REGULI.policies[0]), {
    ok: true,
    valoare: { id: "91c4e8d2-3a5b-4c6d-8e7f-0a1b2c3d4e5f", text: "Nu lăsa punctul medical sub doi oameni.", sursa: "panou" },
  });
  const cu = (source: unknown) => regulaDinApi({ ...REGULI.policies[0], source });
  assert.deepEqual([cu("chat"), cu("human"), cu("robot"), cu(undefined), cu("toString")].map((r) => (r.ok ? r.valoare.sursa : "eroare")), ["chat", "panou", null, null, null]);
  for (const rau of [
    null,
    [],
    { id: "x" },
    { ...REGULI.policies[0], created_at: "ieri" },
    { ...REGULI.policies[0], text: 3 },
    { ...REGULI.policies[0], id: "<script>alert(1)</script>" },
    { ...REGULI.policies[0], id: "../mode" },
    { ...REGULI.policies[0], id: "91c4e8d2-3a5b-4c6d-8e7f-0a1b2c3d4e5f/../x" },
    { ...REGULI.policies[0], text: "x".repeat(281) },
    { ...REGULI.policies[0], text: "" },
  ])
    assert.equal(regulaDinApi(rau).ok, false, JSON.stringify(rau));
});

// --- Fluxul live ---

test("mesajele fluxului live care privesc agentul", () => {
  const d = mesajDinApi("decision", DECIZIE, CTX);
  assert.equal(d?.fel, "decizie");
  assert.deepEqual(mesajDinApi("agent", STARE_AGENT, CTX), { fel: "agent", mod: "autonom", stare: { fel: "activ" } });
  assert.deepEqual(mesajDinApi("operations_updated", { as_of: "2025-07-12T18:41:00Z", topics: ["decisions"] }, CTX), {
    fel: "operatiuni",
    golite: true,
    porti: false,
    scor: false,
    posturi: false,
  });
  assert.deepEqual(mesajDinApi("operations_updated", { as_of: "2025-07-12T18:41:00Z", topics: ["gate_staffing", "situation"] }, CTX), {
    fel: "operatiuni",
    golite: false,
    porti: true,
    scor: false,
    posturi: false,
  });
  assert.deepEqual(mesajDinApi("operations_updated", { as_of: "2025-07-12T18:41:00Z", topics: ["operations"] }, CTX), {
    fel: "operatiuni",
    golite: false,
    porti: true,
    scor: true,
    posturi: true,
  });
  assert.equal(mesajDinApi("clock", { now: "2025-07-12T18:41:00Z", speed: 10, running: false }, CTX)?.fel, "ceas");
  // Ce nu privește agentul sau nu are forma contractului nu oprește nimic.
  assert.equal(mesajDinApi("positions", {}, CTX), null);
  assert.deepEqual(mesajDinApi("decision", { id: 1 }, CTX), { fel: "decizie_necitita", id: null });
  assert.deepEqual(mesajDinApi("decision", { id: "rupta" }, CTX), { fel: "decizie_necitita", id: "rupta" });
  assert.equal(mesajDinApi("operations_updated", {}, CTX), null);
});

test("lista de reguli: o regulă cu id care nu e UUID sau cu text peste 280 de caractere se aruncă, restul rămân", () => {
  const bun = REGULI.policies[0];
  const r = reguliDinApi({
    ...REGULI,
    policies: [
      { ...bun, id: "orice", text: "id stricat" },
      bun,
      { ...bun, id: "0d9c3a11-5b7e-4f60-8a21-3c4d5e6f7a80", text: "x".repeat(281) },
      { ...bun, id: "0d9c3a11-5b7e-4f60-8a21-3c4d5e6f7a81", text: "x".repeat(280) },
      { id: 3 },
      null,
    ],
  });
  assert.ok(r.ok);
  assert.deepEqual(r.valoare.map((x) => x.id), [bun.id, "0d9c3a11-5b7e-4f60-8a21-3c4d5e6f7a81"]);
});

test("lista de reguli: o regulă invizibilă după curățare se aruncă; textul arătat e cel curățat (fără U+202E)", () => {
  const bun = REGULI.policies[0];
  const id = (n: number) => `0d9c3a11-5b7e-4f60-8a21-3c4d5e6f7a${String(n).padStart(2, "0")}`;
  const r = reguliDinApi({
    ...REGULI,
    policies: [
      { ...bun, id: id(1), text: "‎‏" },
      { ...bun, id: id(2), text: "Nu închide ‮Acces rapid Vest" },
      { ...bun, id: id(3), text: "ㅤ⠀" },
      { ...bun, id: id(4), text: "\u{E0041}­" },
    ],
  });
  assert.ok(r.ok);
  assert.deepEqual(r.valoare.map((x) => [x.id, x.text]), [[id(2), "Nu închide Acces rapid Vest"]]);
  assert.equal(regulaDinApi({ ...bun, text: "‪‬" }).ok, false, "răspunsul lui addPolicy, la fel");
});
