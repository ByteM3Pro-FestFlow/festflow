import assert from "node:assert/strict";
import { test } from "node:test";
import { PAUZE_MS, STABILA_MS, creeazaReconectare } from "./reconectare.ts";

test("fluxul căzut se redeschide tot mai rar: 1,5 s, 3 s, 6 s, 12 s, apoi 15 s", () => {
  assert.deepEqual(PAUZE_MS, [1500, 3000, 6000, 12000, 15000]);
  const r = creeazaReconectare();
  // Fluxul nu se deschide deloc (`null`) sau cade repede.
  assert.deepEqual([r.pauza(null), r.pauza(null), r.pauza(2000), r.pauza(null), r.pauza(null), r.pauza(null)], [1500, 3000, 6000, 12000, 15000, 15000]);
});

test("după o legătură care a ținut 10 s, pauza revine la 1,5 s", () => {
  assert.equal(STABILA_MS, 10_000);
  const r = creeazaReconectare();
  r.pauza(null);
  r.pauza(null);
  assert.equal(r.pauza(9_999), 6000, "sub 10 s nu ajunge");
  assert.equal(r.pauza(10_000), 1500);
  assert.equal(r.pauza(null), 3000);
});
