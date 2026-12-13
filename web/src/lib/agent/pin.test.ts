import assert from "node:assert/strict";
import { test } from "node:test";
import { ANTET_PIN, CHEIE_PIN, type IntrebarePin, cuPin } from "./pin.ts";

// Un server de test cu PIN-ul 4321 și o fereastră de test care răspunde ce i se spune.
const PIN = "4321";
const raspuns401 = () => Response.json({ ok: false, cod: "pin", text: "PIN greșit." }, { status: 401 });

function stocare(initial?: string) {
  const m = new Map<string, string>(initial === undefined ? [] : [[CHEIE_PIN, initial]]);
  return { getItem: (k: string) => m.get(k) ?? null, setItem: (k: string, v: string) => void m.set(k, v), m };
}

function server() {
  const trimise: string[] = [];
  return {
    trimise,
    trimite: async (pin: string) => {
      trimise.push(pin);
      return pin === PIN ? Response.json({ ok: true }) : raspuns401();
    },
  };
}

function fereastra(raspunsuri: (string | null)[]) {
  const cerute: boolean[] = [];
  let inchisa = 0;
  const i: IntrebarePin = {
    async cere(gresit) {
      cerute.push(gresit);
      return raspunsuri.shift() ?? null;
    },
    gata: () => void inchisa++,
  };
  return { i, cerute, inchisa: () => inchisa };
}

test("numele antetului și cheia din sessionStorage, comune cu turul și camera de control", () => {
  assert.equal(ANTET_PIN, "X-Control-Pin");
  assert.equal(CHEIE_PIN, "festflow-pin");
});

test("cu PIN-ul bun ținut minte: o singură cerere, fără întrebare", async () => {
  const s = server();
  const f = fereastra([]);
  const r = await cuPin(s.trimite, { stocare: stocare(PIN), intrebare: f.i });
  assert.equal(r?.status, 200);
  assert.deepEqual(s.trimise, [PIN]);
  assert.deepEqual(f.cerute, []);
  assert.equal(f.inchisa(), 0);
});

test("fără PIN: întreabă, repetă comanda o dată cu PIN-ul dat și îl ține minte", async () => {
  const s = server();
  const st = stocare();
  const f = fereastra([PIN]);
  const r = await cuPin(s.trimite, { stocare: st, intrebare: f.i });
  assert.equal(r?.status, 200);
  assert.deepEqual(s.trimise, ["", PIN]);
  assert.deepEqual(f.cerute, [false], "prima întrebare nu spune „PIN greșit”");
  assert.equal(st.m.get(CHEIE_PIN), PIN);
  assert.equal(f.inchisa(), 1);
});

test("un PIN greșit: fereastra rămâne, spune „PIN greșit”, iar fiecare PIN dat repetă comanda o singură dată", async () => {
  const s = server();
  const f = fereastra(["1111", "2222", PIN]);
  const r = await cuPin(s.trimite, { stocare: stocare(), intrebare: f.i });
  assert.equal(r?.status, 200);
  assert.deepEqual(s.trimise, ["", "1111", "2222", PIN]);
  assert.deepEqual(f.cerute, [false, true, true]);
  assert.equal(f.inchisa(), 1);
});

test("un PIN vechi ținut minte și refuzat: întrebarea spune de la început că e greșit", async () => {
  const s = server();
  const f = fereastra([PIN]);
  await cuPin(s.trimite, { stocare: stocare("0000"), intrebare: f.i });
  assert.deepEqual(f.cerute, [true]);
});

test("„Renunță”: comanda nu mai pleacă, rezultatul este `null`, fereastra se închide", async () => {
  const s = server();
  const f = fereastra([null]);
  assert.equal(await cuPin(s.trimite, { stocare: stocare(), intrebare: f.i }), null);
  assert.deepEqual(s.trimise, [""]);
  assert.equal(f.inchisa(), 1);
});

test("un 401 care nu e despre PIN și orice alt răspuns trec neatinse; fără fereastră, 401 ajunge la cine a cerut", async () => {
  const f = fereastra([PIN]);
  const alt = await cuPin(async () => Response.json({ ok: false, cod: "acces" }, { status: 401 }), { stocare: stocare(), intrebare: f.i });
  assert.equal(alt?.status, 401);
  assert.deepEqual(f.cerute, []);
  const faraFereastra = await cuPin(server().trimite, { stocare: stocare(), intrebare: null });
  assert.equal(faraFereastra?.status, 401);
  assert.deepEqual(await faraFereastra?.json(), { ok: false, cod: "pin", text: "PIN greșit." }, "corpul se poate citi încă");
});

test("o eroare de rețea la repetare închide fereastra și ajunge la cine a cerut", async () => {
  const f = fereastra([PIN]);
  let n = 0;
  const trimite = async () => {
    if (n++ === 0) return raspuns401();
    throw new Error("rețea");
  };
  await assert.rejects(cuPin(trimite, { stocare: stocare(), intrebare: f.i }));
  assert.equal(f.inchisa(), 1);
});
