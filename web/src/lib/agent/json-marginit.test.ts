import assert from "node:assert/strict";
import { test } from "node:test";
import { LIMITA_JSON_API, jsonMarginit } from "./json-marginit.ts";

/** Un corp de `octeti` octeți, în bucăți de 64 KiB, care numără cât s-a citit din el. */
function corp(octeti: number) {
  const BUCATA = 64 * 1024;
  const stare = { citit: 0, anulat: false };
  const cap = new TextEncoder().encode('{"a":"');
  const coada = new TextEncoder().encode('"}');
  const plin = new Uint8Array(BUCATA).fill(0x78);
  const body = new ReadableStream<Uint8Array>({
    pull(c) {
      const ramas = octeti - stare.citit;
      if (ramas <= 0) return c.close();
      let b: Uint8Array;
      if (stare.citit === 0) b = cap;
      else if (ramas === coada.length) b = coada;
      else b = plin.subarray(0, Math.min(BUCATA, ramas - coada.length));
      stare.citit += b.length;
      c.enqueue(b);
    },
    cancel: () => void (stare.anulat = true),
  });
  return { body, stare };
}

test("E2: un răspuns JSON chiar sub 2 MiB se citește întreg", async () => {
  assert.equal(LIMITA_JSON_API, 2 * 1024 * 1024);
  const c = corp(LIMITA_JSON_API);
  const x = await jsonMarginit(new Response(c.body));
  assert.equal((x as { a: string }).a.length, LIMITA_JSON_API - 8);
});

test("E2: peste 2 MiB citirea se oprește aproape de limită, corpul se anulează și rezultatul e eroare de formă", async () => {
  const c = corp(100 * 1024 * 1024);
  const oprire = new AbortController();
  await assert.rejects(jsonMarginit(new Response(c.body), oprire), /prea mare/);
  assert.ok(c.stare.citit <= LIMITA_JSON_API + 128 * 1024, `citit ${c.stare.citit}`);
  assert.equal(c.stare.anulat, true);
  assert.equal(oprire.signal.aborted, true, "apelul spre API se oprește");
});
