import assert from "node:assert/strict";
import { test } from "node:test";
import { TABLOU_PROBA } from "./date-proba.ts";
import { creeazaZbor } from "./flux.ts";
import { creeazaMagazin } from "./magazin.ts";

/** Un ceas de test: timerele așteaptă până le rulează testul, în ordinea în care au fost programate. */
function ceas() {
  const coada: { ms: number; f: () => void }[] = [];
  return {
    programeaza: (ms: number, f: () => void) => {
      coada.push({ ms, f });
    },
    asteapta: () => coada.length,
    /** Rulează tot, inclusiv timerele programate de cele rulate, și lasă promisiunile să se rezolve. */
    async ruleazaTot() {
      while (coada.length > 0) {
        coada.shift()!.f();
        await new Promise((r) => setImmediate(r));
      }
    },
  };
}

const ID = "d-2140-notificare-vest";
const stari = (t: ReturnType<ReturnType<typeof creeazaMagazin>["stare"]>, id: string) =>
  t.decizii.find((d) => d.id === id)!.actiuni.map((a) => a.stare);

test("o comandă trimisă se termină și când nimeni nu mai ascultă, iar registrul se golește", async () => {
  const c = ceas();
  const m = creeazaMagazin(TABLOU_PROBA, c.programeaza);
  const zbor = creeazaZbor();
  let anunturi = 0;
  const opreste = m.abonare(() => anunturi++);
  const raspuns = zbor.ruleaza(ID, "accepta", () => m.comenzi.accepta(ID));
  assert.deepEqual(zbor.stare().inZbor, { [ID]: "accepta" });
  opreste(); // omul pleacă din secțiune înainte de răspuns
  await c.ruleazaTot();
  assert.deepEqual(await raspuns, { ok: true });
  assert.equal(anunturi, 0, "nimeni nu mai ascultă");
  const inapoi = m.abonare(() => {});
  assert.deepEqual(stari(m.stare(), ID), ["aplicata"]);
  assert.deepEqual(zbor.stare(), { inZbor: {}, erori: {} });
  assert.equal(c.asteapta(), 0, "nu rămâne niciun timer");
  inapoi();
});

test("anularea trece prin „în anulare” și devine anulată, tot fără ascultători", async () => {
  const c = ceas();
  const m = creeazaMagazin(TABLOU_PROBA, c.programeaza);
  const zbor = creeazaZbor();
  const raspuns = zbor.ruleaza("d-2136-vest", "anuleaza", () => m.comenzi.anuleaza("d-2136-vest"));
  await c.ruleazaTot();
  assert.deepEqual(await raspuns, { ok: true });
  assert.deepEqual(stari(m.stare(), "d-2136-vest"), ["anulata", "anulata"]);
  assert.deepEqual(zbor.stare().inZbor, {});
});

test("fără nicio comandă nu se programează nimic, iar o comandă care nu se potrivește răspunde cu un mesaj", async () => {
  const c = ceas();
  const m = creeazaMagazin(TABLOU_PROBA, c.programeaza);
  m.abonare(() => {})();
  assert.equal(c.asteapta(), 0);
  const r = m.comenzi.anuleaza("d-2122-arena");
  await c.ruleazaTot();
  assert.deepEqual(await r, { ok: false, mesaj: "Decizia nu mai poate fi anulată." });
  assert.equal(c.asteapta(), 0);
});

test("ascultătorii aflați sunt anunțați la fiecare schimbare, iar numărul celor care așteaptă se recalculează", async () => {
  const c = ceas();
  const m = creeazaMagazin(TABLOU_PROBA, c.programeaza);
  let anunturi = 0;
  m.abonare(() => anunturi++);
  assert.equal(m.asteaptaAccept(), 1);
  m.comenzi.accepta(ID);
  await c.ruleazaTot();
  assert.equal(anunturi, 2, "acceptul și executarea");
  assert.equal(m.asteaptaAccept(), 0);
});
