import assert from "node:assert/strict";
import { test } from "node:test";
import { PASI, SCENARIU, VITEZA_CALMA, ora } from "./demo.ts";
import {
  CONTINUA_AGENT,
  DESCHIDERE_FARA_MOMENTE,
  FINAL_FARA_MOMENTE,
  INCHEIERE,
  OPRESTE_CEASUL,
  PORNIRE_AGENT,
  TEXTE,
  citesteMomente,
  deschidere,
  finalul,
  intre,
  legenda,
  oraSerii,
} from "./demo-agent.ts";
import type { StareSim } from "./simulator";

/** `hello.moments` așa cum le trimite simulatorul pentru `seara-agent` (PROTOCOL.md: `start_t`, `end_t`). */
const SEARA = [
  ["tren", "18:40", "19:25"],
  ["poarta", "19:45", "20:20"],
  ["baruri", "20:40", "21:15"],
  ["zona", "21:35", "22:25"],
  ["medical", "22:45", "23:20"],
  ["intarziere", "23:40", "00:30"],
].map(([id, at, until]) => ({ id, title: id, text: "…", start_t: ora(at), end_t: ora(until) }));

const MOMENTE = citesteMomente(SEARA);
const la = (text: string) => legenda(MOMENTE, ora(text));

test("textele: deschiderea și cele dintre momente au ora din momente", () => {
  assert.equal(
    la("17:00").text,
    "Seara agentului: 6.000 de oameni din program, dispecerul automat pornit. Derulăm până la primul moment, la 18:40",
  );
  assert.equal(la("19:30").text, "Seara merge mai repede până la următorul moment, la 19:45");
  assert.equal(la("01:00").text, "Seara agentului s-a încheiat. Ceasul stă, ca scorul să rămână pe ecran");
  assert.equal(la("18:50").text, TEXTE.tren);
  assert.deepEqual(Object.keys(TEXTE), ["tren", "poarta", "baruri", "zona", "medical", "intarziere"]);
});

test("granițele: textul momentului apare exact cu două minute înainte și pleacă exact la sfârșit", () => {
  assert.deepEqual(legenda(MOMENTE, ora("18:38") - 1), { cheie: "deschidere", text: deschidere("18:40"), panaLa: ora("18:38") });
  assert.deepEqual(la("18:38"), { cheie: "tren", text: TEXTE.tren, panaLa: ora("19:25") });
  assert.equal(legenda(MOMENTE, ora("19:25") - 1).cheie, "tren");
  assert.deepEqual(la("19:25"), { cheie: "intre:poarta", text: intre("19:45"), panaLa: ora("19:43") });
  assert.equal(la("19:43").cheie, "poarta");
  assert.equal(la("20:20").cheie, "intre:baruri");
  assert.equal(la("20:38").cheie, "baruri");
  assert.equal(la("21:33").cheie, "zona");
  assert.equal(la("22:43").cheie, "medical");
  assert.equal(la("23:38").cheie, "intarziere");
});

test("după miezul nopții: 00:15 ține de aceeași seară, iar 00:30 încheie turul", () => {
  assert.equal(la("00:15").cheie, "intarziere");
  assert.equal(legenda(MOMENTE, ora("00:30") - 1).cheie, "intarziere");
  assert.deepEqual(la("00:30"), { cheie: "incheiere", text: INCHEIERE, panaLa: null });
  assert.equal(finalul(MOMENTE), ora("00:30"));
  assert.equal(oraSerii(ora("00:30")), "00:30");
  assert.equal(oraSerii(ora("18:40") + 59), "18:40");
});

test("momentele venite în altă ordine se citesc în ordinea orelor", () => {
  assert.deepEqual(citesteMomente([...SEARA].reverse()), MOMENTE);
  assert.deepEqual(MOMENTE.map((m) => m.id), ["tren", "poarta", "baruri", "zona", "medical", "intarziere"]);
});

test("un id fără text în panou se sare, iar un text fără moment nu apare", () => {
  const cuNecunoscut = citesteMomente([{ id: "ploaie", start_t: ora("18:00"), end_t: ora("18:20") }, SEARA[1]]);
  assert.deepEqual(cuNecunoscut.map((m) => m.id), ["poarta"]);
  // Doar `poarta`: deschiderea duce direct la ea, iar după ea turul se încheie.
  assert.equal(legenda(cuNecunoscut, ora("18:40")).text, deschidere("19:45"));
  assert.equal(legenda(cuNecunoscut, ora("19:43")).cheie, "poarta");
  assert.equal(legenda(cuNecunoscut, ora("20:20")).cheie, "incheiere");
  // `__proto__` sau `toString` nu sunt texte, deși orice obiect le are.
  assert.deepEqual(citesteMomente([{ id: "toString", start_t: 0, end_t: 60 }, { id: "__proto__", start_t: 0, end_t: 60 }]), []);
});

test("momente stricate: fără id, fără ore, ore de necitit sau sfârșit înainte de început se ignoră", () => {
  const stricate = [
    { start_t: ora("18:40"), end_t: ora("19:25") },
    { id: 7, start_t: ora("18:40"), end_t: ora("19:25") },
    { id: "tren" },
    { id: "poarta", start_t: "19:45", end_t: ora("20:20") },
    { id: "baruri", start_t: Number.NaN, end_t: ora("21:15") },
    { id: "zona", at: "25:00", until: "22:25" },
    { id: "medical", start_t: ora("23:20"), end_t: ora("22:45") },
    { id: "intarziere", start_t: ora("23:40"), end_t: ora("23:40") },
    null,
    "tren",
  ];
  assert.deepEqual(citesteMomente(stricate), []);
  assert.deepEqual(citesteMomente({ tren: SEARA[0] }), []);
  assert.deepEqual(citesteMomente(undefined), []);
});

test("orele scrise ca în scenariu (`at`, `until`) se citesc și ele, cu 00:30 după miezul nopții", () => {
  assert.deepEqual(citesteMomente([{ id: "intarziere", at: "23:40", until: "00:30" }]), [
    { id: "intarziere", inceput: ora("23:40"), sfarsit: ora("00:30") },
  ]);
});

test("un id repetat contează o dată", () => {
  assert.deepEqual(citesteMomente([SEARA[0], { ...SEARA[0], start_t: ora("20:00"), end_t: ora("20:30") }]).length, 1);
});

test("fără niciun moment: deschiderea fără oră până la 00:30, apoi încheierea", () => {
  assert.deepEqual(legenda([], 0), { cheie: "deschidere", text: DESCHIDERE_FARA_MOMENTE, panaLa: FINAL_FARA_MOMENTE });
  assert.equal(legenda([], ora("00:29")).cheie, "deschidere");
  assert.equal(legenda([], ora("00:30")).cheie, "incheiere");
  assert.equal(finalul([]), ora("00:30"));
});

test("comenzile turului nou: o singură pornire, fără viteză după ea și fără niciun eveniment", () => {
  assert.deepEqual(PORNIRE_AGENT, [{ cmd: "restart", scenario: "seara-agent" }, { cmd: "clock", running: true }]);
  for (const c of [...PORNIRE_AGENT, CONTINUA_AGENT, OPRESTE_CEASUL]) {
    assert.ok(c.cmd === "restart" || c.cmd === "clock", `${c.cmd} nu e o comandă a turului nou`);
    assert.ok(!("speed" in c), "turul nou nu dă niciodată o viteză");
  }
  assert.deepEqual(CONTINUA_AGENT, { cmd: "clock", running: true });
  assert.deepEqual(OPRESTE_CEASUL, { cmd: "clock", running: false });
});

test("turul vechi a rămas neschimbat: titluri, viteze și comenzi", () => {
  const stare = { incidents: [{ id: 4, kind: "network_outage", label: "" }] } as unknown as StareSim;
  const pasi = PASI.map((p) => ({
    titlu: p.titlu,
    viteza: p.viteza,
    comenzi: typeof p.comenzi === "function" ? p.comenzi(stare) : p.comenzi,
    tine: p.tine,
    panaLa: p.panaLa,
    celMult: p.celMult,
  }));
  assert.equal(SCENARIU, "seara-demo");
  assert.equal(VITEZA_CALMA, 10);
  assert.deepEqual(pasi, [
    {
      titlu: "O seară nouă de festival: pornim de la 17:00 și derulăm până vin primii oameni",
      viteza: 600,
      comenzi: [
        { cmd: "restart", scenario: "seara-demo" },
        { cmd: "set", key: "dispatcher", value: true },
        { cmd: "clock", running: true, speed: 600 },
      ],
      tine: undefined, panaLa: ora("18:30"), celMult: 40,
    },
    {
      titlu: "18:30. Încetinim: lumea intră pe la cele două accese și se împarte pe zone",
      viteza: 30, comenzi: [{ cmd: "clock", running: true, speed: 30 }], tine: 9, panaLa: undefined, celMult: undefined,
    },
    {
      titlu: "Un val de 1.200 de oameni la Acces rapid Vest: coada crește, iar dispecerul trimite personal la poartă",
      viteza: 30,
      comenzi: [{ cmd: "wave", count: 1200, gate: "poarta-vest", spread_s: 180, label: "Val demo la Vest" }],
      tine: 8, panaLa: undefined, celMult: undefined,
    },
    {
      titlu: "Închidem Acces rapid Vest: coada se golește, oamenii pornesc spre Acces rapid Est",
      viteza: 30, comenzi: [{ cmd: "gate", id: "poarta-vest", open: false }], tine: 12, panaLa: undefined, celMult: undefined,
    },
    {
      titlu: "Redeschidem Vestul: sosirile se împart din nou pe cele două accese",
      viteza: 30, comenzi: [{ cmd: "gate", id: "poarta-vest", open: true }], tine: 7, panaLa: undefined, celMult: undefined,
    },
    {
      titlu: "Urgență medicală în Nibiru Arena: dispecerul trimite singur medicii",
      viteza: 30, comenzi: [{ cmd: "challenge", kind: "medical", zone: "arena", severity: 2 }], tine: undefined, panaLa: undefined, celMult: 28,
    },
    {
      titlu: "Cade rețeaua: telefoanele tac, cifrele rămân pe loc",
      viteza: 30, comenzi: [{ cmd: "incident", kind: "network_outage", duration_s: 3600 }], tine: 10, panaLa: undefined, celMult: undefined,
    },
    {
      titlu: "Rețeaua revine: telefoanele trimit ce au strâns și cifrele ajung din urmă",
      viteza: 30, comenzi: [{ cmd: "incident", kind: "clear", id: 4 }], tine: 8, panaLa: undefined, celMult: undefined,
    },
    {
      titlu: "Derulăm spre headliner: Arena se umple, iar prognoza pe artist urcă",
      viteza: 600, comenzi: [{ cmd: "clock", running: true, speed: 600 }], tine: undefined, panaLa: ora("23:45"), celMult: 75,
    },
    {
      titlu: "23:45, înainte de A$AP Rocky. Seara merge mai departe, în ritm calm",
      viteza: 10, comenzi: [{ cmd: "clock", running: true, speed: 10 }], tine: 6, panaLa: undefined, celMult: undefined,
    },
  ]);
  // Pasul medical se încheie după starea provocării; regula ei rămâne aceeași.
  const medical = PASI[5].panaCand!;
  assert.equal(medical({ challenges: [{ label: "Urgență medicală în Arena", state: "resolved" }] } as unknown as StareSim), true);
  assert.equal(medical({ challenges: [{ label: "Urgență medicală în Arena", state: "open" }] } as unknown as StareSim), false);
});
