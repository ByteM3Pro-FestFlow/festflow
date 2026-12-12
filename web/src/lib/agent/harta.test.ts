import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { test } from "node:test";
import { TABLOU_PROBA } from "./date-proba.ts";
import { type CatalogHarta, angajatiDeLaAgent, chipuriHarta, locDeAratat, scurtAgent, selectiePentru, textAgent, textAgentLa } from "./harta.ts";
import { aplica } from "./stare.ts";
import type { Actiune, Decizie, Loc, StareActiune } from "./tipuri.ts";

// Harta reală, citită ca în `lib/harta.ts` (care importă `.geojson`, deci nu se poate încărca aici).
type Element = { properties: { kind: string; id: string; zone_id?: string } };
const geojson = JSON.parse(readFileSync(join(import.meta.dirname, "../../../../map/demo-map.geojson"), "utf8")) as { features: Element[] };
const fel = (k: string) => geojson.features.filter((e) => e.properties.kind === k).map((e) => e.properties);
const HARTA: CatalogHarta = {
  porti: fel("gate").map((p) => ({ id: p.id })),
  zone: [...fel("zone"), ...fel("perimeter")].map((p) => ({ id: p.id })),
  puncte: fel("poi").map((p) => ({ id: p.id, zona: p.zone_id! })),
  alei: fel("path").map((p) => ({ id: p.id })),
};

const loc = (f: Loc["fel"], id: string, nume = id): Loc => ({ fel: f, id, nume });

test("fiecare poartă, zonă și alee din hartă se arată direct", () => {
  assert.ok(HARTA.porti.length >= 4 && HARTA.zone.length >= 9 && HARTA.alei.length > 0);
  for (const { id } of HARTA.porti) assert.deepEqual(selectiePentru(loc("poarta", id), HARTA), { selectie: { fel: "poarta", id } });
  for (const { id } of HARTA.zone) assert.deepEqual(selectiePentru(loc("zona", id), HARTA), { selectie: { fel: "zona", id } });
  for (const { id } of HARTA.alei) assert.deepEqual(selectiePentru(loc("alee", id), HARTA), { selectie: { fel: "alee", id } });
});

test("un stand se arată prin zona lui, cu punctul de interes alături", () => {
  for (const p of HARTA.puncte) {
    assert.deepEqual(selectiePentru(loc("stand", p.id), HARTA), { selectie: { fel: "zona", id: p.zona }, punct: p.id });
  }
  assert.deepEqual(selectiePentru(loc("stand", "mancare-american-ice-cream-2"), HARTA), {
    selectie: { fel: "zona", id: "food-corner" },
    punct: "mancare-american-ice-cream-2",
  });
});

test("un incident, un loc lipsă sau un id necunoscut nu au loc pe hartă", () => {
  assert.equal(selectiePentru(null, HARTA), null);
  assert.equal(selectiePentru(loc("incident", "inc-1"), HARTA), null);
  assert.equal(selectiePentru(loc("incident", "poarta-vest"), HARTA), null);
  assert.equal(selectiePentru(loc("poarta", "poarta-nord"), HARTA), null);
  assert.equal(selectiePentru(loc("zona", "poarta-vest"), HARTA), null, "felul trebuie să se potrivească");
  assert.equal(selectiePentru(loc("stand", "bar-inexistent"), HARTA), null);
  assert.equal(selectiePentru(loc("alee", "alee-inexistenta"), HARTA), null);
});

test("un stand a cărui zonă nu e pe hartă nu are loc", () => {
  const h: CatalogHarta = { ...HARTA, puncte: [{ id: "bar-x", zona: "zona-stearsa" }] };
  assert.equal(selectiePentru(loc("stand", "bar-x"), h), null);
});

test("fiecare loc din datele de probă se rezolvă pe harta reală", () => {
  const locuri = TABLOU_PROBA.decizii.flatMap((d) => d.actiuni.flatMap((a) => [a.loc, a.mutare?.la, a.mutare?.deLa]));
  for (const l of locuri) if (l) assert.ok(selectiePentru(l, HARTA), `${l.fel} ${l.id}`);
});

test("locul unei decizii este primul loc din acțiunile ei; fără loc arătabil, nimic", () => {
  const pe = (id: string) => TABLOU_PROBA.decizii.find((d) => d.id === id)!;
  assert.deepEqual(locDeAratat(pe("d-2140-notificare-vest"), HARTA), {
    loc: { fel: "poarta", id: "poarta-vest", nume: "Acces rapid Vest" },
    selectie: { fel: "poarta", id: "poarta-vest" },
  });
  assert.deepEqual(locDeAratat(pe("d-2132-scena"), HARTA)?.selectie, { fel: "zona", id: "scena-centrala" });
  assert.equal(locDeAratat(pe("d-2138-hype-play"), HARTA), null, "o întrebare fără acțiuni");
  assert.equal(locDeAratat(pe("d-2134-est"), HARTA), null, "o decizie fără acțiune");
  const d = pe("d-2140-notificare-vest");
  const cuIncident: Decizie = { ...d, actiuni: [{ ...d.actiuni[0], loc: loc("incident", "inc-7", "Incident lângă scenă") }] };
  assert.equal(locDeAratat(cuIncident, HARTA), null);
  const faraLoc: Decizie = { ...d, actiuni: [{ ...d.actiuni[0], loc: null }, { ...d.actiuni[0], id: "a2", loc: loc("zona", "arena") }] };
  assert.deepEqual(locDeAratat(faraLoc, HARTA)?.selectie, { fel: "zona", id: "arena" }, "prima acțiune care are un loc");
});

// --- Angajații trimiși de agent ---

const ARENA = loc("poarta", "poarta-arena", "Poarta Arenei");
const SCENA = loc("zona", "scena-centrala", "Scena centrală");
let nr = 0;
const muta = (stare: StareActiune, n: number, la: Loc, deLa: Loc | null = null): Actiune => ({
  id: `a-${nr++}`, fel: "muta_angajati", text: "", treapta: "automata", stare, loc: la, sePoateAnula: false, mutare: { n, deLa, la },
});
const decizie = (...actiuni: Actiune[]): Decizie => ({
  id: `d-${nr++}`, laOra: "21:00", declansator: "", rezumat: "", motiv: "", dovezi: [], actiuni, rezultat: null, simulat: true, fel: "actiune",
});

test("doar mutările aplicate sau în curs de anulare se numără", () => {
  const STARI: [StareActiune, boolean][] = [
    ["aplicata", true], ["in_anulare", true],
    ["propusa", false], ["in_executie", false], ["refuzata", false], ["respinsa", false], ["expirata", false], ["esuata", false], ["anulata", false],
  ];
  for (const [s, conteaza] of STARI)
    assert.deepEqual(angajatiDeLaAgent([decizie(muta(s, 3, ARENA))]), conteaza ? [{ loc: ARENA, n: 3 }] : [], s);
});

test("două decizii spre același loc se adună; locurile sunt în ordinea numelui", () => {
  const r = angajatiDeLaAgent([decizie(muta("aplicata", 2, SCENA)), decizie(muta("aplicata", 4, ARENA)), decizie(muta("in_anulare", 1, ARENA))]);
  assert.deepEqual(r, [{ loc: ARENA, n: 5 }, { loc: SCENA, n: 2 }]);
});

test("o mutare anulată iese din sumă; o acțiune fără `mutare` nu se numără", () => {
  const faraMutare: Actiune = { ...muta("aplicata", 9, ARENA), fel: "deschide_linie" };
  delete faraMutare.mutare;
  assert.deepEqual(angajatiDeLaAgent([decizie(muta("anulata", 2, ARENA), muta("aplicata", 3, ARENA)), decizie(faraMutare)]), [{ loc: ARENA, n: 3 }]);
  assert.deepEqual(angajatiDeLaAgent([decizie(faraMutare)]), []);
  assert.deepEqual(angajatiDeLaAgent([]), []);
});

test("se numără destinația mutării, nu locul acțiunii; zero sau un număr greșit nu se numără", () => {
  const a = { ...muta("aplicata", 2, SCENA), loc: ARENA };
  assert.deepEqual(angajatiDeLaAgent([decizie(a)]), [{ loc: SCENA, n: 2 }]);
  assert.deepEqual(angajatiDeLaAgent([decizie(muta("aplicata", 0, SCENA), muta("aplicata", Number.NaN, SCENA))]), []);
});

test("datele de probă: Poarta Arenei +4, Acces rapid Vest +2, Scena centrală +2", () => {
  assert.deepEqual(
    angajatiDeLaAgent(TABLOU_PROBA.decizii).map(({ loc: l, n }) => [l.id, n]),
    [["poarta-vest", 2], ["poarta-arena", 4], ["scena-centrala", 2]],
  );
  assert.deepEqual(chipuriHarta(TABLOU_PROBA.decizii, HARTA), [
    { selectie: { fel: "poarta", id: "poarta-vest" }, n: 2 },
    { selectie: { fel: "poarta", id: "poarta-arena" }, n: 4 },
    { selectie: { fel: "zona", id: "scena-centrala" }, n: 2 },
  ]);
});

test("pe hartă: standurile din aceeași zonă se adună pe zonă; un loc pe care harta nu-l are lipsește", () => {
  const c = chipuriHarta(
    [
      decizie(muta("aplicata", 1, loc("stand", "mancare-american-ice-cream-2", "American Ice Cream"))),
      decizie(muta("aplicata", 2, loc("zona", "food-corner", "Food Corner"))),
      decizie(muta("aplicata", 5, loc("incident", "inc-1", "Incident"))),
    ],
    HARTA,
  );
  assert.deepEqual(c, [{ selectie: { fel: "zona", id: "food-corner" }, n: 3 }]);
});

test("acceptul unei mutări propuse adaugă angajații după aplicare; anularea îi scoate", () => {
  const propusa = { ...muta("propusa", 3, ARENA), sePoateAnula: false };
  let t = { ...TABLOU_PROBA, decizii: [{ ...decizie(propusa), id: "d-noua" }] };
  assert.deepEqual(angajatiDeLaAgent(t.decizii), []);
  t = aplica(t, { fel: "accepta", decizieId: "d-noua" });
  assert.deepEqual(angajatiDeLaAgent(t.decizii), [], "în execuție încă nu");
  t = aplica(t, { fel: "executata", decizieId: "d-noua" });
  assert.deepEqual(angajatiDeLaAgent(t.decizii), [{ loc: ARENA, n: 3 }]);
  t = aplica(t, { fel: "anuleaza", decizieId: "d-noua" });
  assert.deepEqual(angajatiDeLaAgent(t.decizii), [{ loc: ARENA, n: 3 }], "cât se anulează, angajații sunt încă acolo");
  t = aplica(t, { fel: "anulata", decizieId: "d-noua" });
  assert.deepEqual(angajatiDeLaAgent(t.decizii), []);
});

test("textul pentru cititorul de ecran", () => {
  assert.equal(textAgent(1), "1 angajat trimis de agent");
  assert.equal(textAgent(3), "3 angajați trimiși de agent");
  assert.equal(textAgent(20), "20 de angajați trimiși de agent");
});

test("forma scurtă de pe hartă și textul insignei unei porți", () => {
  assert.equal(scurtAgent(2), "+2");
  assert.equal(scurtAgent(12), "+12");
  assert.equal(textAgentLa(2, "Acces rapid Vest"), "2 angajați trimiși de agent la Acces rapid Vest");
  assert.equal(textAgentLa(1, "Poarta Arenei"), "1 angajat trimis de agent la Poarta Arenei");
  assert.equal(textAgentLa(20, "Poarta Arenei"), "20 de angajați trimiși de agent la Poarta Arenei");
});
