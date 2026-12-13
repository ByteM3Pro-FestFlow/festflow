import assert from "node:assert/strict";
import { test } from "node:test";
import { posturiDinApi } from "./din-api.ts";
import {
  MAX_CARDURI,
  TEXT_SERVER_TACE,
  carduri,
  deAcoperit,
  partiRezerva,
  textDeLa,
  textFaraTablou,
  textFixati,
  textInca,
  textLipsa,
  textPeDrum,
  textRezerva,
  textSursa,
  vederePersonal,
} from "./posturi.ts";
import type { Post, PosturiServer, Rezerva } from "./tipuri";

const ms = (ts: string) => Date.parse(ts);

/** Un rând `PostStaffing` din contract, cu ce se schimbă. */
const postApi = (o: Record<string, unknown> = {}) => ({
  place: { kind: "gate", id: "poarta-vest", name: "Acces rapid Vest" },
  label: "Coadă la Acces rapid Vest",
  required: 4,
  present: 1,
  en_route: 1,
  pinned: 1,
  shortfall: 2,
  severity: 0.8,
  since: "2025-07-12T18:30:00Z",
  detail: "coadă 180, așteptare 2,4 min",
  staff: [
    { role: "gate", present: 1, en_route: 1 },
    { role: "security", present: 0, en_route: 0 },
  ],
  ...o,
});

const operatiuni = (o: Record<string, unknown> = {}) => ({
  event_id: "beach-please-2025",
  as_of: "2025-07-12T18:42:00Z",
  received_at: "2026-12-13T09:14:05Z",
  age_seconds: 2,
  status: "ok",
  simulated: true,
  gates: [],
  posts: [postApi()],
  incidents: [],
  staff_pool: [
    { role: "security", total: 12, free: 4, pinned: 2 },
    { role: "gate", total: 8, free: 2, pinned: 1 },
    { role: "medical", total: 3, free: 1, pinned: 0 },
  ],
  ...o,
});

const mapat = (x: unknown, numeLoc?: Parameters<typeof posturiDinApi>[1]): PosturiServer => {
  const m = posturiDinApi(x, numeLoc);
  assert.ok(m.ok, m.ok ? "" : m.eroare);
  return m.valoare;
};

// --- Mapperul ---

test("posturile: fiecare câmp, cu numele de la server", () => {
  const d = mapat(operatiuni());
  assert.deepEqual(d, {
    stare: { fel: "ok" },
    laMs: ms("2025-07-12T18:42:00Z"),
    simulat: true,
    posturi: [
      {
        loc: { fel: "poarta", id: "poarta-vest", nume: "Acces rapid Vest" },
        eticheta: "Coadă la Acces rapid Vest",
        necesar: 4,
        prezenti: 1,
        peDrum: 1,
        fixati: 1,
        lipsa: 2,
        gravitate: 0.8,
        deLaMs: ms("2025-07-12T18:30:00Z"),
        detaliu: "coadă 180, așteptare 2,4 min",
        peRoluri: [
          { rol: "poarta", cati: 2 },
          { rol: "paza", cati: 0 },
        ],
      },
    ],
    rezerva: [
      { rol: "paza", total: 12, liberi: 4, fixati: 2 },
      { rol: "poarta", total: 8, liberi: 2, fixati: 1 },
      { rol: "medical", total: 3, liberi: 1, fixati: 0 },
    ],
    necitite: 0,
  });
});

test("posturile: câmpurile opționale lipsă rămân lipsă; numele din harta comună când serverul nu îl dă", () => {
  const p = postApi({ place: { kind: "zone", id: "arena" }, label: undefined, since: undefined, detail: null, staff: [] });
  delete (p as Record<string, unknown>).label;
  const d = mapat(operatiuni({ posts: [p], as_of: undefined }), (fel, id) => (fel === "zona" && id === "arena" ? "Nibiru Arena" : undefined));
  assert.equal(d.laMs, null);
  assert.deepEqual(d.posturi[0], {
    loc: { fel: "zona", id: "arena", nume: "Nibiru Arena" },
    necesar: 4,
    prezenti: 1,
    peDrum: 1,
    fixati: 1,
    lipsa: 2,
    gravitate: 0.8,
    peRoluri: [],
  });
  // Fără nume nicăieri, id-ul.
  assert.equal(mapat(operatiuni({ posts: [postApi({ place: { kind: "poi", id: "bar-1" } })] })).posturi[0].loc.nume, "bar-1");
  // Toate felurile de loc din contract.
  const feluri = ["gate", "zone", "path", "poi", "incident"].map((kind) => mapat(operatiuni({ posts: [postApi({ place: { kind, id: "x", name: "X" } })] })).posturi[0].loc.fel);
  assert.deepEqual(feluri, ["poarta", "zona", "alee", "stand", "incident"]);
});

test("no_data: fără date, cu vârsta în minute; orice status necunoscut tot fără date", () => {
  assert.deepEqual(mapat(operatiuni({ status: "no_data", age_seconds: 200 })).stare, { fel: "fara_date", minute: 3, aSosit: true });
  assert.deepEqual(mapat(operatiuni({ status: "no_data", age_seconds: 61 })).stare, { fel: "fara_date", minute: 1, aSosit: true });
  // Sub un minut (nu ar trebui, dar) tot „1 min”, nu „0 min”.
  assert.deepEqual(mapat(operatiuni({ status: "no_data", age_seconds: 5 })).stare, { fel: "fara_date", minute: 1, aSosit: true });
  // Înainte de primul tablou: fără vârstă.
  assert.deepEqual(mapat(operatiuni({ status: "no_data", age_seconds: undefined, as_of: undefined, posts: [], staff_pool: [] })).stare, { fel: "fara_date", minute: null, aSosit: false });
  // Un tablou vechi fără vârstă: a sosit, dar nu se știe de cât timp.
  assert.deepEqual(mapat(operatiuni({ status: "no_data", age_seconds: undefined })).stare, { fel: "fara_date", minute: null, aSosit: true });
  assert.deepEqual(mapat(operatiuni({ status: "no_data", age_seconds: -3 })).stare, { fel: "fara_date", minute: null, aSosit: true });
  assert.deepEqual(mapat(operatiuni({ status: "no_data", age_seconds: "mult" })).stare, { fel: "fara_date", minute: null, aSosit: true });
  // Un `as_of` care nu e o oră tot spune că a sosit ceva.
  const stricat = mapat(operatiuni({ status: "no_data", age_seconds: null, as_of: "ieri" }));
  assert.deepEqual([stricat.stare, stricat.laMs], [{ fel: "fara_date", minute: null, aSosit: true }, null]);
  assert.deepEqual(mapat(operatiuni({ status: "stale" })).stare, { fel: "fara_date", minute: 1, aSosit: true });
});

test("no_data la margini: `as_of` null fără vârstă, vârsta rotunjită în jos, vârsta zero e o vârstă știută", () => {
  // `as_of` null, ca și lipsa lui: niciun tablou, deci „nu a sosit încă”, nu „e vechi”.
  const nul = mapat(operatiuni({ status: "no_data", age_seconds: undefined, as_of: null }));
  assert.deepEqual(nul.stare, { fel: "fara_date", minute: null, aSosit: false });
  assert.deepEqual(vederePersonal({ ok: true, date: nul }), { fel: "fara_date", text: "Fără date: tabloul operațional nu a sosit încă." });
  // 119 s sunt 1 min (în jos), nu 2.
  const aproape = mapat(operatiuni({ status: "no_data", age_seconds: 119 }));
  assert.deepEqual(aproape.stare, { fel: "fara_date", minute: 1, aSosit: true });
  assert.deepEqual(vederePersonal({ ok: true, date: aproape }), { fel: "fara_date", text: "Fără date: tabloul operațional nu a mai sosit de 1 min." });
  // 0 s este o vârstă știută: textul cu minute, nu cel cu ora tabloului.
  const zero = mapat(operatiuni({ status: "no_data", age_seconds: 0, as_of: "2025-07-12T18:47:00Z" }));
  assert.deepEqual(zero.stare, { fel: "fara_date", minute: 1, aSosit: true });
  assert.deepEqual(vederePersonal({ ok: true, date: zero }), { fel: "fara_date", text: "Fără date: tabloul operațional nu a mai sosit de 1 min." });
});

test("rândurile stricate se lasă deoparte și se numără", () => {
  const stricate = [
    null,
    "post",
    postApi({ place: null }),
    postApi({ place: { kind: "gate" } }),
    postApi({ required: -1 }),
    postApi({ present: 1.5 }),
    postApi({ en_route: "1" }),
    postApi({ pinned: undefined }),
    postApi({ shortfall: Number.NaN }),
    postApi({ severity: 1.2 }),
    postApi({ severity: -0.1 }),
    postApi({ label: 3 }),
    postApi({ detail: {} }),
    postApi({ since: "ieri" }),
    postApi({ staff: "multi" }),
    postApi({ staff: [{ role: "gate", present: -1, en_route: 0 }] }),
    postApi({ staff: [{ role: "gate", present: 1, en_route: 0.5 }] }),
    postApi({ staff: [{ role: "gate", present: 100_001, en_route: 0 }] }),
    // Numere uriașe: întregi pentru JavaScript, dar nu un număr de angajați.
    postApi({ required: 1e21, shortfall: 1e21 }),
    postApi({ required: 100_001 }),
    postApi({ present: 100_001 }),
    postApi({ en_route: 1e6 }),
    postApi({ pinned: 100_001 }),
    postApi({ shortfall: 100_001 }),
    postApi({ required: Infinity }),
  ];
  const d = mapat(
    operatiuni({
      posts: [postApi(), ...stricate],
      staff_pool: [
        { role: "gate", total: 1, free: 1, pinned: 0 },
        { role: "gate", total: -1, free: 0, pinned: 0 },
        { role: "gate" },
        7,
        { role: "gate", total: 10, free: -1, pinned: 0 },
        { role: "medical", total: 10, free: 1.5, pinned: 0 },
        { role: "security", total: 10, free: 2, pinned: -1 },
        { role: "security", total: 100_001, free: 0, pinned: 0 },
      ],
    }),
  );
  assert.equal(d.posturi.length, 1);
  assert.deepEqual(d.rezerva, [{ rol: "poarta", total: 1, liberi: 1, fixati: 0 }]);
  assert.equal(d.necitite, stricate.length + 7);
});

test("limita numărului de angajați: 100.000 trece, 100.001 nu", () => {
  const d = mapat(operatiuni({ posts: [postApi({ required: 100_000, present: 0, en_route: 0, pinned: 0, shortfall: 100_000 })], staff_pool: [{ role: "gate", total: 100_000, free: 100_000, pinned: 0 }] }));
  assert.equal(d.posturi[0].necesar, 100_000);
  assert.equal(d.rezerva[0].liberi, 100_000);
  assert.equal(d.necitite, 0);
});

test("un tablou fără forma contractului este o eroare, nu un tablou gol", () => {
  for (const x of [null, [], { status: "ok" }, operatiuni({ simulated: "da" }), operatiuni({ posts: {} }), operatiuni({ staff_pool: null }), operatiuni({ status: 1 })])
    assert.equal(posturiDinApi(x).ok, false);
});

test("un rol necunoscut devine „alt rol”; un fel de loc necunoscut rămâne doar cu un nume de la server", () => {
  const d = mapat(
    operatiuni({
      posts: [
        postApi({ staff: [{ role: "catering", present: 2, en_route: 1 }] }),
        postApi({ place: { kind: "stage", id: "s1", name: "Scena nouă" } }),
        postApi({ place: { kind: "stage", id: "s2" }, label: "Coadă la scena nouă" }),
        postApi({ place: { kind: "stage", id: "s3" }, label: undefined }),
        postApi({ place: { kind: "stage", id: "s4", name: "  " }, label: "" }),
      ],
      staff_pool: [{ role: "catering", total: 5, free: 3, pinned: 0 }],
    }),
  );
  assert.deepEqual(d.posturi[0].peRoluri, [{ rol: "alt", cati: 3 }]);
  assert.deepEqual(d.posturi[1].loc, { fel: "necunoscut", id: "s1", nume: "Scena nouă" });
  assert.deepEqual(d.posturi[2].loc, { fel: "necunoscut", id: "s2", nume: "Coadă la scena nouă" });
  assert.equal(d.posturi.length, 3);
  assert.equal(d.necitite, 2);
  assert.deepEqual(d.rezerva, [{ rol: "alt", total: 5, liberi: 3, fixati: 0 }]);
});

test("câmpurile în plus nu trec, nici unul care seamănă cu un număr de vizitatori", () => {
  const d = mapat(
    operatiuni({
      posts: [postApi({ visitors: 4200, people: { hidden: false, people: 4200 }, person_id: "p-17", place: { kind: "zone", id: "arena", name: "Nibiru Arena", lat: 43.9, lon: 28.6 }, staff: [{ role: "gate", present: 1, en_route: 0, names: ["Ana"] }] })],
      staff_pool: [{ role: "gate", total: 3, free: 1, pinned: 0, ids: ["a", "b"] }],
    }),
  );
  const json = JSON.stringify(d);
  for (const interzis of ["4200", "visitors", "people", "p-17", "43.9", "28.6", "Ana", "ids", "person"]) assert.ok(!json.includes(interzis), interzis);
  assert.deepEqual(Object.keys(d.posturi[0]).sort(), ["deLaMs", "detaliu", "eticheta", "fixati", "gravitate", "lipsa", "loc", "necesar", "peDrum", "peRoluri", "prezenti"]);
  assert.deepEqual(Object.keys(d.posturi[0].loc).sort(), ["fel", "id", "nume"]);
  assert.deepEqual(Object.keys(d.posturi[0].peRoluri[0]).sort(), ["cati", "rol"]);
  assert.deepEqual(Object.keys(d.rezerva[0]).sort(), ["fixati", "liberi", "rol", "total"]);
});

// --- Ordinea și textele ---

const post = (nume: string, o: Partial<Post> = {}): Post => ({
  loc: { fel: "zona", id: nume, nume },
  necesar: 3,
  prezenti: 1,
  peDrum: 0,
  fixati: 0,
  lipsa: 2,
  gravitate: 0.5,
  peRoluri: [],
  ...o,
});

test("ordinea: gravitatea descrescător, apoi de când așteaptă, apoi numele; doar cele cu lipsă", () => {
  const lista = [
    post("Berăria", { gravitate: 0.5, deLaMs: 2000 }),
    post("Arena", { gravitate: 0.5, deLaMs: 2000 }),
    post("Fără început", { gravitate: 0.5 }),
    post("Vechi", { gravitate: 0.5, deLaMs: 1000 }),
    post("Grav", { gravitate: 0.9, deLaMs: 9000 }),
    post("Complet", { gravitate: 1, lipsa: 0 }),
    post("Șanț", { gravitate: 0.1 }),
    post("Scenă", { gravitate: 0.1 }),
  ];
  assert.deepEqual(
    deAcoperit(lista).map((p) => p.loc.nume),
    ["Grav", "Vechi", "Arena", "Berăria", "Fără început", "Scenă", "Șanț"],
  );
});

test("cel mult 8 carduri; restul se numără", () => {
  const multe = Array.from({ length: 11 }, (_, i) => post(`Loc ${String(i).padStart(2, "0")}`, { gravitate: 1 - i / 100 }));
  const { carduri: c, inca } = carduri(multe);
  assert.equal(c.length, MAX_CARDURI);
  assert.equal(inca, 3);
  assert.equal(c[0].loc.nume, "Loc 00");
  assert.deepEqual(carduri(multe.slice(0, 8)).inca, 0);
  assert.deepEqual(carduri([]), { carduri: [], inca: 0 });
});

test("pluralele: 1, 2, 19, 20, 101", () => {
  assert.deepEqual([1, 2, 19, 20, 101].map(textLipsa), [
    "Mai trebuie 1 angajat",
    "Mai trebuie 2 angajați",
    "Mai trebuie 19 angajați",
    "Mai trebuie 20 de angajați",
    "Mai trebuie 101 angajați",
  ]);
  assert.deepEqual([1, 2, 19, 20, 101].map(textPeDrum), ["1 este pe drum", "2 sunt pe drum", "19 sunt pe drum", "20 sunt pe drum", "101 sunt pe drum"]);
  assert.deepEqual([1, 2, 19, 20, 101].map(textFixati), [
    "1 trimis prin comandă",
    "2 trimiși prin comandă",
    "19 trimiși prin comandă",
    "20 de trimiși prin comandă",
    "101 trimiși prin comandă",
  ]);
  assert.deepEqual([1, 2, 19, 20, 101].map(textInca), ["și încă 1 loc", "și încă 2 locuri", "și încă 19 locuri", "și încă 20 de locuri", "și încă 101 locuri"]);
});

test("rândul rezervei", () => {
  const r = (rol: Rezerva["rol"], liberi: number): Rezerva => ({ rol, total: liberi + 3, liberi, fixati: 1 });
  assert.equal(textRezerva([r("medical", 1), r("poarta", 2), r("paza", 4)]), "Liberi acum: 4 la pază · 2 la porți · 1 medical");
  assert.equal(textRezerva([r("medical", 0), r("poarta", 2), r("paza", 0)]), "Liberi acum: 2 la porți");
  assert.equal(textRezerva([r("medical", 2), r("alt", 1), r("alt", 2)]), "Liberi acum: 2 medicali · 3 cu alt rol");
  assert.equal(textRezerva([r("medical", 20), r("paza", 1000)]), "Liberi acum: 1.000 la pază · 20 de medicali");
  assert.equal(textRezerva([r("paza", 1), r("poarta", 21), r("medical", 20)]), "Liberi acum: 1 la pază · 21 la porți · 20 de medicali");
  assert.equal(textRezerva([r("medical", 0), r("paza", 0)]), "Niciun angajat liber acum.");
  assert.equal(textRezerva([]), "");
  assert.equal(partiRezerva([]), null);
  assert.deepEqual(partiRezerva([r("paza", 4)]), [{ n: "4", rest: "la pază" }]);
});

test("ora tabloului, „de la” și „fără date”", () => {
  assert.equal(textSursa(ms("2025-07-12T18:42:00Z")), "Din tabloul operațional al serverului · 21:42");
  assert.equal(textSursa(null), "Din tabloul operațional al serverului");
  assert.equal(textDeLa(ms("2025-07-12T18:30:00Z")), "de la 21:30");
  assert.equal(textFaraTablou(4, true, ms("2025-07-12T18:42:00Z")), "Fără date: tabloul operațional nu a mai sosit de 4 min.");
  // Fără vârstă, ora tabloului pe ceasul serii.
  assert.equal(textFaraTablou(null, true, ms("2025-07-12T18:47:00Z")), "Fără date: tabloul operațional nu a mai sosit de la 21:47.");
  // Un tablou a cărui oră nu se poate citi.
  assert.equal(textFaraTablou(null, true, null), "Fără date: tabloul operațional e vechi.");
  assert.equal(textFaraTablou(null, true, Number.NaN), "Fără date: tabloul operațional e vechi.");
  // Niciun tablou.
  assert.equal(textFaraTablou(null, false, null), "Fără date: tabloul operațional nu a sosit încă.");
});

test("vederea personalului după starea părții", () => {
  assert.deepEqual(vederePersonal(null), { fel: "se_citeste" });
  assert.deepEqual(vederePersonal({ ok: false, text: "x", neimplementat: true }), { fel: "panou" });
  assert.deepEqual(vederePersonal({ ok: false, text: "serverul nu a răspuns la timp" }), { fel: "fara_date", text: TEXT_SERVER_TACE });
  const nodata = mapat(operatiuni({ status: "no_data", age_seconds: 300 }));
  assert.deepEqual(vederePersonal({ ok: true, date: nodata }), { fel: "fara_date", text: "Fără date: tabloul operațional nu a mai sosit de 5 min." });
  const faraVarsta = mapat(operatiuni({ status: "no_data", age_seconds: undefined, as_of: "2025-07-12T18:47:00Z" }));
  assert.deepEqual(vederePersonal({ ok: true, date: faraVarsta }), { fel: "fara_date", text: "Fără date: tabloul operațional nu a mai sosit de la 21:47." });
  const date = mapat(
    operatiuni({
      posts: [
        postApi({ place: { kind: "zone", id: "arena", name: "Nibiru Arena" }, required: 5, present: 2, en_route: 1, shortfall: 2 }),
        postApi({ place: { kind: "zone", id: "arena", name: "Nibiru Arena" }, required: 1, present: 1, en_route: 0, shortfall: 0 }),
        postApi(),
      ],
    }),
  );
  const v = vederePersonal({ ok: true, date });
  assert.equal(v.fel, "server");
  assert.deepEqual(v.fel === "server" && v.peZona, { arena: { prezenti: 3, necesar: 6, peDrum: 1, lipsa: 2 } });
  assert.equal(v.fel === "server" && v.rezerva, "Liberi acum: 4 la pază · 2 la porți · 1 medical");
  const faraRezerva = vederePersonal({ ok: true, date: mapat(operatiuni({ staff_pool: [] })) });
  assert.equal(faraRezerva.fel === "server" && faraRezerva.rezerva, "");
});
