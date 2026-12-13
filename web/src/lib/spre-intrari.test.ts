import assert from "node:assert/strict";
import { test } from "node:test";
import { ASCUNS, alinieriDeIncercat, cutieEticheta, grupeApropiere, idCardPoarta, locEticheta, spreIntrari, textPeDrum, zoneApropiere } from "./spre-intrari.ts";

const HARTA = new Map([
  ["poarta-vest", "Acces rapid Vest"],
  ["poarta-est", "Acces rapid Est"],
]);

test("cifra vizibilă devine „N oameni pe drum”, în ordinea primită", () => {
  const v = spreIntrari(
    {
      gates: [
        { gate_id: "poarta-est", name: "Est", on_the_way: { hidden: false, people: 60, devices: 12 } },
        { gate_id: "poarta-vest", name: "Vest", on_the_way: { hidden: false, people: 95, devices: 19 } },
      ],
    },
    HARTA,
  );
  assert.deepEqual(v, {
    porti: [
      { id: "poarta-est", nume: "Est", fel: "valoare", text: "60 de oameni pe drum" },
      { id: "poarta-vest", nume: "Vest", fel: "valoare", text: "95 de oameni pe drum" },
    ],
    toateAscunse: false,
  });
});

test("o cifră ascunsă este „cifră ascunsă”, niciodată zero, un număr sau „sub 10”", () => {
  const v = spreIntrari(
    {
      gates: [
        { gate_id: "poarta-vest", on_the_way: { hidden: true } },
        // Un server greșit care trimite și `people` la o cifră ascunsă tot nu o arată.
        { gate_id: "poarta-est", on_the_way: { hidden: true, people: 7 } },
      ],
    },
    HARTA,
  )!;
  assert.deepEqual(v.porti.map((p) => [p.fel, p.text]), [["ascuns", ASCUNS], ["ascuns", ASCUNS]]);
  assert.ok(v.porti.every((p) => !p.text.includes("7") && !p.text.includes("0 oameni")));
});

test("toate ascunse: nota apare; una vizibilă o oprește", () => {
  const ascunse = spreIntrari({ gates: [{ gate_id: "poarta-vest", on_the_way: { hidden: true } }] }, HARTA)!;
  assert.equal(ascunse.toateAscunse, true);
  const amestec = spreIntrari(
    {
      gates: [
        { gate_id: "poarta-vest", on_the_way: { hidden: true } },
        { gate_id: "poarta-est", on_the_way: { hidden: false, people: 0, devices: 0 } },
      ],
    },
    HARTA,
  )!;
  assert.equal(amestec.toateAscunse, false);
  assert.equal(amestec.porti[1].text, "0 oameni pe drum");
});

test("fără `gates` sau cu listă goală, vederea rămâne ca până acum", () => {
  assert.equal(spreIntrari({}, HARTA), null);
  assert.equal(spreIntrari({ gates: [] }, HARTA), null);
  assert.equal(spreIntrari(null, HARTA), null);
});

test("numele: din răspuns, apoi din hartă, apoi id-ul", () => {
  const v = spreIntrari(
    {
      gates: [
        { gate_id: "poarta-vest", name: "Vest din API", on_the_way: { hidden: true } },
        { gate_id: "poarta-est", name: "  ", on_the_way: { hidden: true } },
        { gate_id: "poarta-noua", on_the_way: { hidden: true } },
      ],
    },
    HARTA,
  )!;
  assert.deepEqual(v.porti.map((p) => p.nume), ["Vest din API", "Acces rapid Est", "poarta-noua"]);
});

test("închis la eroare: `hidden` lipsă ascunde, `people` lipsă dă „–”, nu zero", () => {
  const v = spreIntrari(
    {
      gates: [
        { gate_id: "poarta-vest", on_the_way: {} as never },
        { gate_id: "poarta-est", on_the_way: { hidden: false } },
      ],
    },
    HARTA,
  )!;
  assert.deepEqual(v.porti.map((p) => [p.fel, p.text]), [["ascuns", ASCUNS], ["lipsa", "–"]]);
  assert.equal(v.toateAscunse, false);
});

test("pluralul: 1, 2, 19, 20, 101", () => {
  assert.equal(textPeDrum(1), "1 om pe drum");
  assert.equal(textPeDrum(2), "2 oameni pe drum");
  assert.equal(textPeDrum(19), "19 oameni pe drum");
  assert.equal(textPeDrum(20), "20 de oameni pe drum");
  assert.equal(textPeDrum(101), "101 oameni pe drum");
  assert.equal(textPeDrum(1500), "1.500 de oameni pe drum");
});

const patrat: [number, number][] = [[28.63, 43.97], [28.631, 43.97], [28.631, 43.971], [28.63, 43.971], [28.63, 43.97]];

test("din hartă se aleg doar zonele de apropiere întregi", () => {
  const zone = zoneApropiere([
    { type: "Feature", properties: { kind: "approach_zone", id: "apropiere-vest", gate_id: "poarta-vest" }, geometry: { type: "Polygon", coordinates: [patrat] } },
    { type: "Feature", properties: { kind: "zone", id: "arena", name: "Arena" }, geometry: { type: "Polygon", coordinates: [patrat] } },
    { type: "Feature", properties: { kind: "gate", id: "poarta-vest" }, geometry: { type: "Point", coordinates: [28.64, 43.96] } },
    // Fără `gate_id`, fără id sau cu altă geometrie: nu se desenează.
    { type: "Feature", properties: { kind: "approach_zone", id: "fara-poarta" }, geometry: { type: "Polygon", coordinates: [patrat] } },
    { type: "Feature", properties: { kind: "approach_zone", gate_id: "poarta-est" }, geometry: { type: "Polygon", coordinates: [patrat] } },
    { type: "Feature", properties: { kind: "approach_zone", id: "punct", gate_id: "poarta-est" }, geometry: { type: "Point", coordinates: [28.64, 43.96] } },
    { type: "Feature", properties: { kind: "approach_zone", id: "est", gate_id: "poarta-est" }, geometry: { type: "Polygon", coordinates: [patrat.slice(0, 2)] } },
    null,
  ]);
  assert.deepEqual(zone, [{ id: "apropiere-vest", poarta: "poarta-vest", contur: patrat }]);
});

test("o hartă fără zone de apropiere nu dă nimic", () => {
  assert.deepEqual(zoneApropiere([]), []);
  assert.deepEqual(
    zoneApropiere([{ type: "Feature", properties: { kind: "zone", id: "arena" }, geometry: { type: "Polygon", coordinates: [patrat] } }]),
    [],
  );
});

test("id-ul cardului porții din „Agent”", () => {
  assert.equal(idCardPoarta("poarta-vest"), "poarta-card-poarta-vest");
});

test("două zone ale aceleiași intrări dau o singură etichetă", () => {
  const a: [number, number][] = [[1, 1], [2, 1], [2, 2], [1, 1]];
  const b: [number, number][] = [[5, 5], [6, 5], [6, 6], [5, 5]];
  const c: [number, number][] = [[9, 9], [9, 8], [8, 8], [9, 9]];
  const grupe = grupeApropiere([
    { id: "vest-alee", poarta: "poarta-vest", contur: a },
    { id: "est-faleza", poarta: "poarta-est", contur: c },
    { id: "vest-gara", poarta: "poarta-vest", contur: b },
  ]);
  assert.deepEqual(grupe, [
    { poarta: "poarta-vest", colturi: [...a, ...b] },
    { poarta: "poarta-est", colturi: c },
  ]);
  assert.deepEqual(grupeApropiere([]), []);
});

test("eticheta stă dincolo de grup, cu textul crescând în afara incintei", () => {
  const centru = { x: 100, y: 100 };
  const patratLa = (x: number, y: number) => [{ x, y }, { x: x + 10, y }, { x: x + 10, y: y + 10 }, { x, y: y + 10 }];
  // La vest: textul se termină la zonă, la stânga colțului celui mai depărtat.
  const vest = locEticheta(centru, patratLa(40, 95));
  assert.equal(vest.aliniere, "stanga");
  assert.ok(vest.x < 40 && Math.abs(vest.y - 100) < 1e-9);
  // La est: textul începe de la zonă.
  const est = locEticheta(centru, patratLa(150, 95));
  assert.equal(est.aliniere, "dreapta");
  assert.ok(est.x > 160);
  // Mai mult la nord sau la sud decât în lateral: centrată, deasupra sau dedesubt.
  assert.equal(locEticheta(centru, patratLa(110, 20)).aliniere, "sus");
  assert.ok(locEticheta(centru, patratLa(110, 20)).y < 20);
  assert.equal(locEticheta(centru, patratLa(80, 170)).aliniere, "jos");
  assert.ok(locEticheta(centru, patratLa(80, 170)).y > 180);
  // Peste centru: sub grup.
  assert.equal(locEticheta(centru, patratLa(95, 95)).aliniere, "jos");
});

test("când alinierea aleasă e ocupată, se încearcă sub punct, în lateral și deasupra la urmă", () => {
  assert.deepEqual(alinieriDeIncercat("stanga"), ["stanga", "jos", "dreapta", "sus"]);
  assert.deepEqual(alinieriDeIncercat("sus"), ["sus", "jos", "stanga", "dreapta"]);
  assert.deepEqual(cutieEticheta({ x: 100, y: 50 }, "stanga", 80, 20), { x: 20, y: 40, w: 80, h: 20 });
  assert.deepEqual(cutieEticheta({ x: 100, y: 50 }, "dreapta", 80, 20), { x: 100, y: 40, w: 80, h: 20 });
  assert.deepEqual(cutieEticheta({ x: 100, y: 50 }, "sus", 80, 20), { x: 60, y: 30, w: 80, h: 20 });
  assert.deepEqual(cutieEticheta({ x: 100, y: 50 }, "jos", 80, 20), { x: 60, y: 50, w: 80, h: 20 });
});
