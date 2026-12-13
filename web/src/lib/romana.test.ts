import assert from "node:assert/strict";
import { test } from "node:test";
import { numar, plural } from "./romana.ts";

test("numere cu punct la mii și minusul adevărat", () => {
  assert.deepEqual([0, 7, 1500, 100_000, -2, -0].map(numar), ["0", "7", "1.500", "100.000", "−2", "0"]);
});

test("„de” după regula limbii: 1 singular; 2–19 și x01–x19 fără; restul cu", () => {
  const n = [1, 2, 19, 20, 21, 99, 100, 101, 119, 120, 1500, 1501];
  assert.deepEqual(
    n.map((x) => plural(x, "angajat", "angajați")),
    ["1 angajat", "2 angajați", "19 angajați", "20 de angajați", "21 de angajați", "99 de angajați", "100 de angajați", "101 angajați", "119 angajați", "120 de angajați", "1.500 de angajați", "1.501 angajați"],
  );
  assert.equal(plural(20, "coleg", "colegi"), "20 de colegi");
  assert.equal(plural(0, "angajat", "angajați"), "0 angajați");
});
