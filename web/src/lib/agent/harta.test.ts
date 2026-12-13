import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { test } from "node:test";
import { TABLOU_PROBA } from "./date-test.ts";
import {
  type CatalogHarta, angajatiDeLaAgent, chipuriHarta, locDeAratat, pozitieInsigna, scurtAgent, selectiePentru, textAgent, textAgentLa,
} from "./harta.ts";
import { aplica } from "./stare.ts";
import type { Actiune, Decizie, Loc, StareActiune } from "./tipuri.ts";

// Harta reală, citită ca în `lib/harta.ts` (care importă `.geojson`, deci nu se poate încărca aici).
type Element = { properties: { kind: string; id: string; zone_id?: string; capacity?: number } };
const geojson = JSON.parse(readFileSync(join(import.meta.dirname, "../../../../map/demo-map.geojson"), "utf8")) as { features: Element[] };
const fel = (k: string) => geojson.features.filter((e) => e.properties.kind === k).map((e) => e.properties);
// Ca `catalog-harta.ts`: doar zonele pe care harta le desenează și le poate evidenția (cu capacitate); promenada nu.
const PROMENADA = fel("perimeter")[0].id;
const HARTA: CatalogHarta = {
  porti: fel("gate").map((p) => ({ id: p.id })),
  zone: fel("zone").filter((p) => p.capacity !== undefined).map((p) => ({ id: p.id })),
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

test("un stand dintr-o zonă se arată prin zona lui, cu punctul de interes alături", () => {
  const inZone = HARTA.puncte.filter((p) => p.zona !== PROMENADA);
  assert.ok(inZone.length > 0);
  for (const p of inZone) {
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

test("promenada nu se poate evidenția: nici ca zonă, nici ca zonă a unui stand", () => {
  assert.equal(PROMENADA, "perimetru");
  assert.equal(selectiePentru(loc("zona", PROMENADA, "Promenada Nibiru"), HARTA), null);
  const pePromenada = HARTA.puncte.filter((p) => p.zona === PROMENADA);
  assert.equal(pePromenada.length, 96);
  for (const p of pePromenada) assert.equal(selectiePentru(loc("stand", p.id), HARTA), null, p.id);
  const d = decizie(muta("aplicata", 2, loc("stand", pePromenada[0].id, "Stand")), muta("aplicata", 3, loc("zona", PROMENADA, "Promenada")));
  assert.equal(locDeAratat(d, HARTA), null);
  assert.deepEqual(chipuriHarta([d], HARTA), []);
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

test("locul arătat este primul loc al deciziei, în ordine, pe care harta îl poate arăta", () => {
  const d = TABLOU_PROBA.decizii.find((x) => x.id === "d-2140-notificare-vest")!;
  const cu = (...locuri: Loc[]): Decizie => ({ ...d, actiuni: locuri.map((l, i) => ({ ...d.actiuni[0], id: `a${i}`, loc: l })) });
  const arena = loc("zona", "arena", "Nibiru Arena");
  const vest = loc("poarta", "poarta-vest", "Acces rapid Vest");
  assert.deepEqual(locDeAratat(cu(loc("incident", "inc-1", "Incident"), arena), HARTA), { loc: arena, selectie: { fel: "zona", id: "arena" } });
  assert.deepEqual(locDeAratat(cu(loc("poarta", "poarta-nord"), loc("zona", PROMENADA, "Promenada"), vest), HARTA)?.loc, vest);
  assert.deepEqual(locDeAratat(cu(vest, arena), HARTA)?.loc, vest, "primul, nu ultimul");
  assert.equal(locDeAratat(cu(loc("incident", "inc-1"), loc("zona", PROMENADA)), HARTA), null);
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

test("se numără destinația mutării, nu locul acțiunii", () => {
  const a = { ...muta("aplicata", 2, SCENA), loc: ARENA };
  assert.deepEqual(angajatiDeLaAgent([decizie(a)]), [{ loc: SCENA, n: 2 }]);
});

test("se numără doar un număr întreg pozitiv de angajați", () => {
  for (const n of [2.5, -3, 0, Number.NaN, Number.POSITIVE_INFINITY, -0.5]) {
    assert.deepEqual(angajatiDeLaAgent([decizie(muta("aplicata", n, SCENA))]), [], String(n));
    assert.deepEqual(angajatiDeLaAgent([decizie(muta("aplicata", n, SCENA), muta("aplicata", 2, SCENA))]), [{ loc: SCENA, n: 2 }], `${n} nu se adună`);
  }
  assert.deepEqual(chipuriHarta([decizie(muta("aplicata", 2.5, SCENA))], HARTA), []);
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
  // „Anulează” vine doar de la server (`undoable`): decizia aplicată sosește din nou, cu anularea posibilă.
  const aplicata = t.decizii[0];
  t = aplica(t, { fel: "decizie_noua", decizie: { ...aplicata, actiuni: aplicata.actiuni.map((a) => ({ ...a, sePoateAnula: true })) } });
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

// --- Insigna unei porți, lângă cercul ei ---

const CADRU = { latime: 400, inaltime: 300 };
const INSIGNA = { lat: 24, inalt: 16 };
const atinge = (p: { x: number; y: number }, q: { x: number; y: number; w: number; h: number }) =>
  p.x < q.x + q.w && p.x + INSIGNA.lat > q.x && p.y < q.y + q.h && p.y + INSIGNA.inalt > q.y;

test("insigna: întâi în stânga, pe partea opusă etichetei porții", () => {
  // Eticheta e dedesubt: insigna urcă deasupra cercului (10 px de centru), lipită în stânga lui.
  assert.deepEqual(pozitieInsigna({ x: 200, y: 150 }, INSIGNA, true, CADRU, []), { x: 175, y: 124 });
  // Eticheta e deasupra: insigna coboară.
  assert.deepEqual(pozitieInsigna({ x: 200, y: 150 }, INSIGNA, false, CADRU, []), { x: 175, y: 160 });
});

test("insigna: o poziție ocupată trece la următoarea, în ordinea fixă", () => {
  const stanga = { x: 170, y: 120, w: 10, h: 10 };
  assert.deepEqual(pozitieInsigna({ x: 200, y: 150 }, INSIGNA, true, CADRU, [stanga]), { x: 201, y: 124 }, "dreapta, sus");
  const sus = { x: 150, y: 110, w: 100, h: 20 };
  assert.deepEqual(pozitieInsigna({ x: 200, y: 150 }, INSIGNA, true, CADRU, [sus]), { x: 166, y: 142 }, "stânga cercului");
  const stangaCerc = { x: 150, y: 140, w: 40, h: 10 };
  assert.deepEqual(pozitieInsigna({ x: 200, y: 150 }, INSIGNA, true, CADRU, [sus, stangaCerc]), { x: 210, y: 142 }, "dreapta cercului");
  const dreaptaCerc = { x: 205, y: 140, w: 40, h: 10 };
  assert.equal(pozitieInsigna({ x: 200, y: 150 }, INSIGNA, true, CADRU, [sus, stangaCerc, dreaptaCerc]), null, "nicio poziție liberă");
});

test("insigna nu stă niciodată peste cercul porții", () => {
  for (const sub of [true, false])
    for (const pct of [{ x: 200, y: 150 }, { x: 3, y: 3 }, { x: 397, y: 297 }, { x: 0, y: 150 }]) {
      const p = pozitieInsigna(pct, INSIGNA, sub, CADRU, []);
      if (p) assert.ok(!atinge(p, { x: pct.x - 7, y: pct.y - 7, w: 14, h: 14 }), JSON.stringify({ pct, sub, p }));
    }
});

test("insigna: poziția se verifică după ce e adusă în cadru, nu înainte", () => {
  // Poarta la marginea de sus, cu eticheta dedesubt: „sus” iese din cadru și, adusă înăuntru, ar cădea peste
  // eticheta porții; se trece la o poziție liberă.
  // Fără verificarea de după, prima poziție (deasupra, în afara cadrului) ar părea liberă.
  const eticheta = { x: 20, y: 14, w: 20, h: 22 };
  const p = pozitieInsigna({ x: 30, y: 4 }, INSIGNA, true, CADRU, [eticheta]);
  assert.deepEqual(p, { x: 40, y: 2 }, "dreapta cercului, singura liberă în cadru");
  assert.ok(!atinge(p!, eticheta));
  assert.ok(p.x >= 2 && p.y >= 2 && p.x + INSIGNA.lat <= CADRU.latime - 2 && p.y + INSIGNA.inalt <= CADRU.inaltime - 2, "în cadru");
});

test("insigna: fără loc liber în cadru, nu se desenează", () => {
  const tot = { x: 0, y: 0, w: 400, h: 300 };
  assert.equal(pozitieInsigna({ x: 200, y: 150 }, INSIGNA, true, CADRU, [tot]), null);
  // Colțul hărții, cu eticheta porții peste tot ce rămâne în cadru lângă cerc.
  assert.equal(pozitieInsigna({ x: 2, y: 2 }, INSIGNA, true, CADRU, [{ x: 0, y: 0, w: 60, h: 40 }]), null);
});

// --- Runda 3: cu secțiunea „Agent” oprită, harta trage după ea doar ajutoarele ei, fără textele fluxului ---

/** Modulele încărcate de un fișier, urmând importurile care nu sunt doar de tip (`import type`). */
function inchidere(start: string): Set<string> {
  const vazute = new Set<string>();
  const radacina = join(import.meta.dirname, "..");
  const rezolva = (din: string, spec: string): string | null => {
    const baza = spec.startsWith("@/lib/") ? join(radacina, spec.slice("@/lib/".length)) : spec.startsWith(".") ? join(din, "..", spec) : null;
    if (baza === null) return null;
    for (const c of [baza, `${baza}.ts`, `${baza}.tsx`]) {
      try {
        readFileSync(c);
        if (/\.tsx?$/.test(c)) return c;
      } catch {}
    }
    return null;
  };
  const viziteaza = (f: string) => {
    if (vazute.has(f)) return;
    vazute.add(f);
    for (const m of readFileSync(f, "utf8").matchAll(/^import\s+(?!type\b)[^;]*?from\s+"([^"]+)"/gm)) {
      const tinta = rezolva(f, m[1]);
      if (tinta) viziteaza(tinta);
    }
  };
  viziteaza(join(import.meta.dirname, start));
  return new Set([...vazute].map((f) => f.slice(radacina.length + 1)));
}

test("harta și catalogul ei nu încarcă textele fluxului, magazinul, rutele sau PIN-ul", () => {
  for (const start of ["harta.ts", "catalog-harta.ts"]) {
    const incarcate = [...inchidere(start)].filter((f) => f.startsWith("agent/"));
    assert.deepEqual(
      incarcate.filter((f) => !["agent/harta.ts", "agent/catalog-harta.ts", "agent/cuvinte.ts"].includes(f)),
      [],
      `${start} încarcă: ${incarcate.join(", ")}`,
    );
  }
});
