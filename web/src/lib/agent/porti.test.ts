import assert from "node:assert/strict";
import { test } from "node:test";
import { TABLOU_PROBA } from "./date-test.ts";
import { aspectPoarta, esteCuvant, faraTablou, linieCoada, textAngajati, textLipsa, textSosiri, textSursa } from "./porti.ts";
import type { PoartaPersonal } from "./tipuri.ts";

/** O poartă publică, deschisă și la zi; fiecare test schimbă doar ce verifică. */
const poarta = (p: Partial<PoartaPersonal> = {}): PoartaPersonal => ({
  id: "poarta-vest",
  nume: "Acces rapid Vest",
  deschisa: true,
  sosescIn15: { fel: "valoare", n: 860 },
  coada: 140,
  asteptareSec: 360,
  necesari: 9,
  prezenti: 7,
  peDrum: 0,
  lipsa: 2,
  sursa: "zone_apropiere",
  laOra: "21:40",
  vechimeSec: 20,
  invechit: false,
  ...p,
});

/** Estimarea mai slabă: sosirile împărțite pe porți după intrările recente. Doar pentru teste. */
const IMPARTIRE = poarta({ id: "poarta-est", nume: "Acces rapid Est", sosescIn15: { fel: "valoare", n: 310 }, sursa: "impartire" });

/**
 * Fără tabloul operațional al simulatorului, backendul dă doar estimarea sosirilor: nu se știe dacă poarta e deschisă,
 * câți angajați are, câți îi trebuie, nici coada. Doar pentru teste.
 */
const FARA_TABLOU = poarta({
  deschisa: null,
  necesari: null,
  prezenti: null,
  peDrum: null,
  lipsa: null,
  coada: null,
  asteptareSec: null,
});

test("lipsa de angajați: câți lipsesc, acoperit, în plus, nimic, închisă", () => {
  assert.deepEqual(textLipsa(poarta({ lipsa: 2 })), { text: "Lipsesc 2", ton: "lipsa" });
  assert.deepEqual(textLipsa(poarta({ lipsa: 1 })), { text: "Lipsește 1", ton: "lipsa" });
  assert.deepEqual(textLipsa(poarta({ lipsa: 0 })), { text: "Acoperit", ton: "discret" });
  assert.deepEqual(textLipsa(poarta({ lipsa: -1 })), { text: "1 în plus", ton: "discret" });
  assert.deepEqual(textLipsa(poarta({ lipsa: -3 })), { text: "3 în plus", ton: "discret" });
  assert.equal(textLipsa(poarta({ lipsa: null })), null);
  assert.deepEqual(textLipsa(poarta({ deschisa: false, lipsa: 2 })), { text: "Închisă", ton: "discret" });
  assert.deepEqual(textLipsa(poarta({ deschisa: false, lipsa: null })), { text: "Închisă", ton: "discret" });
});

test("browserul nu socotește lipsa: textul urmează câmpul `lipsa`, chiar când nu se potrivește cu celelalte cifre", () => {
  // 9 − 7 − 0 ar fi 2; backendul spune 5 (de exemplu, știe de un angajat care pleacă). Se arată 5.
  assert.equal(textLipsa(poarta({ necesari: 9, prezenti: 7, peDrum: 0, lipsa: 5 }))?.text, "Lipsesc 5");
  // 9 − 9 − 0 ar fi 0; backendul spune -2.
  assert.equal(textLipsa(poarta({ necesari: 9, prezenti: 9, peDrum: 0, lipsa: -2 }))?.text, "2 în plus");
  // Fără `lipsa`, nimic, chiar dacă celelalte trei cifre există.
  assert.equal(textLipsa(poarta({ necesari: 9, prezenti: 2, peDrum: 0, lipsa: null })), null);
});

test("sosirile: ascunse „prea puțini”, lipsă o liniuță, niciodată o cifră de la 1 la 9", () => {
  assert.equal(textSosiri({ fel: "ascuns" }), "prea puțini");
  assert.equal(textSosiri({ fel: "lipsa" }), "–");
  assert.equal(textSosiri({ fel: "valoare", n: 0 }), "0");
  assert.equal(textSosiri({ fel: "valoare", n: 1 }), "prea puțini");
  assert.equal(textSosiri({ fel: "valoare", n: 9 }), "prea puțini");
  assert.equal(textSosiri({ fel: "valoare", n: 10 }), "10");
  assert.equal(textSosiri({ fel: "valoare", n: 11 }), "11");
  assert.equal(textSosiri({ fel: "valoare", n: 1240 }), "1.240");
  for (let n = 1; n <= 9; n++) assert.equal(textSosiri({ fel: "valoare", n }), "prea puțini", String(n));
});

test("sursa: zonele de apropiere, împărțirea marcată ca estimare, intrările porții din interior", () => {
  assert.deepEqual(textSursa(poarta()), { text: "din zonele de apropiere · 21:40", ton: "discret" });
  assert.deepEqual(textSursa(IMPARTIRE), { text: "Estimare: împărțit după intrările recente · 21:40", ton: "discret" });
  const arena = TABLOU_PROBA.porti.find((p) => p.id === "poarta-arena")!;
  assert.deepEqual(textSursa(arena), { text: "din intrările și coada măsurate · 21:40", ton: "discret" });
  assert.equal(textSosiri(arena.sosescIn15), "–");
});

test("împărțirea arată altfel decât zonele de apropiere: cifra sosirilor e estompată", () => {
  assert.deepEqual(aspectPoarta(poarta()), { sosiri: "normal", angajati: "angajat", rest: "normal" });
  assert.deepEqual(aspectPoarta(IMPARTIRE), { sosiri: "estompat", angajati: "angajat", rest: "normal" });
  assert.ok(textSursa(IMPARTIRE).text.startsWith("Estimare: "));
  assert.ok(!textSursa(poarta()).text.startsWith("Estimare"));
});

test("o poartă învechită: „date vechi de N min”, rotunjit în jos și cel puțin 1, toate cifrele estompate", () => {
  const vechi = (vechimeSec: number) => poarta({ invechit: true, vechimeSec });
  assert.deepEqual(textSursa(vechi(59)), { text: "date vechi de 1 min", ton: "vechi" });
  assert.deepEqual(textSursa(vechi(60)), { text: "date vechi de 1 min", ton: "vechi" });
  assert.deepEqual(textSursa(vechi(119)), { text: "date vechi de 1 min", ton: "vechi" });
  assert.deepEqual(textSursa(vechi(360)), { text: "date vechi de 6 min", ton: "vechi" });
  assert.deepEqual(textSursa(poarta({ invechit: true, vechimeSec: 0 })).text, "date vechi de 1 min");
  // Și o estimare prin împărțire, odată învechită, spune întâi că e veche.
  // O estimare prin împărțire, odată învechită, își păstrează marcajul.
  assert.deepEqual(textSursa({ ...IMPARTIRE, invechit: true, vechimeSec: 400 }), { text: "Estimare · date vechi de 6 min", ton: "vechi" });
  // O vechime care nu e număr: doar „date vechi”, fără minute.
  assert.equal(textSursa(poarta({ invechit: true, vechimeSec: Number.NaN })).text, "date vechi");
  assert.equal(textSursa(poarta({ invechit: true, vechimeSec: Number.POSITIVE_INFINITY })).text, "date vechi");
  assert.equal(textSursa({ ...IMPARTIRE, invechit: true, vechimeSec: Number.NaN }).text, "Estimare · date vechi");
  assert.deepEqual(aspectPoarta(vechi(360)), { sosiri: "estompat", angajati: "estompat", rest: "estompat" });
});

test("o poartă învechită își arată ultimele cifre, nu zero", () => {
  const p = poarta({ invechit: true, vechimeSec: 360, sosescIn15: { fel: "valoare", n: 860 }, coada: 140, asteptareSec: 360, peDrum: 2 });
  assert.equal(textSosiri(p.sosescIn15), "860");
  assert.deepEqual(textAngajati(p), { text: "7 / 9", eticheta: "angajați, din necesari" });
  assert.equal(linieCoada(p), "coadă 140 · 6 min · 2 pe drum");
  assert.equal(textLipsa(p)?.text, "Lipsesc 2");
});

test("angajații: prezenți din necesari; la o poartă închisă doar prezenții; liniuță pentru o cifră lipsă", () => {
  assert.deepEqual(textAngajati(poarta()), { text: "7 / 9", eticheta: "angajați, din necesari" });
  assert.deepEqual(textAngajati(poarta({ necesari: null })), { text: "7 / –", eticheta: "angajați, din necesari" });
  assert.deepEqual(textAngajati(poarta({ prezenti: null, necesari: null })), { text: "– / –", eticheta: "angajați, din necesari" });
  assert.deepEqual(textAngajati(poarta({ deschisa: false, prezenti: 1 })), { text: "1", eticheta: "angajați" });
  assert.deepEqual(textAngajati(poarta({ deschisa: false, prezenti: null })), { text: "–", eticheta: "angajați" });
});

test("linia cozii lasă deoparte ce lipsește sau e zero și ascunde o coadă sub 10 oameni", () => {
  assert.equal(linieCoada(poarta({ coada: 140, asteptareSec: 360, peDrum: 2 })), "coadă 140 · 6 min · 2 pe drum");
  assert.equal(linieCoada(poarta({ coada: 1240, asteptareSec: 95, peDrum: 0 })), "coadă 1.240 · 1 min 35 s");
  assert.equal(linieCoada(poarta({ coada: null, asteptareSec: 45, peDrum: null })), "45 s");
  assert.equal(linieCoada(poarta({ coada: 0, asteptareSec: 0, peDrum: 0 })), "");
  assert.equal(linieCoada(poarta({ coada: null, asteptareSec: null, peDrum: 3 })), "3 pe drum");
  assert.equal(linieCoada(poarta({ coada: 4, asteptareSec: 20, peDrum: 0 })), "prea puțini la coadă · 20 s");
  assert.equal(linieCoada(poarta({ coada: 10, asteptareSec: null, peDrum: 0 })), "coadă 10");
});

test("datele de probă: fiecare poartă are textele ei, fără zero în locul unei cifre ascunse sau lipsă", () => {
  const [vest, est, arena] = ["poarta-vest", "poarta-est", "poarta-arena"].map((id) => TABLOU_PROBA.porti.find((p) => p.id === id)!);
  assert.equal(textLipsa(vest)?.text, "Lipsesc 2");
  assert.equal(textLipsa(est)?.text, "1 în plus");
  assert.equal(textLipsa(arena)?.text, "Acoperit cu cei pe drum");
  assert.equal(textSosiri(est.sosescIn15), "prea puțini");
  assert.equal(est.sursa, "impartire");
  assert.equal(textSursa(est).text, "Estimare · date vechi de 6 min");
  assert.equal(linieCoada(arena), "coadă 170 · 4 min · 3 pe drum");
});

test("fără tablou operațional: „Fără date”, niciodată zero sau „Acoperit”", () => {
  assert.equal(faraTablou(FARA_TABLOU), true);
  assert.deepEqual(textLipsa(FARA_TABLOU), { text: "Fără date", ton: "discret" });
  assert.deepEqual(textAngajati(FARA_TABLOU), { text: "–", eticheta: "angajați: fără tablou operațional" });
  assert.equal(linieCoada(FARA_TABLOU), "");
  // Chiar dacă ar mai veni o coadă, linia ei nu se arată fără tablou.
  assert.equal(linieCoada({ ...FARA_TABLOU, coada: 140, asteptareSec: 360 }), "");
  // Sosirile și sursa lor se arată normal.
  assert.equal(textSosiri(FARA_TABLOU.sosescIn15), "860");
  assert.deepEqual(textSursa(FARA_TABLOU), { text: "din zonele de apropiere · 21:40", ton: "discret" });
  assert.deepEqual(aspectPoarta(FARA_TABLOU), { sosiri: "normal", angajati: "estompat", rest: "normal" });
});

test("doar lipsa necunoscută, restul cunoscut: niciun text de lipsă, nu „Fără date”", () => {
  const p = poarta({ lipsa: null });
  assert.equal(faraTablou(p), false);
  assert.equal(textLipsa(p), null);
  assert.deepEqual(textAngajati(p), { text: "7 / 9", eticheta: "angajați, din necesari" });
  // Starea porții necunoscută, dar cu angajații știuți: se arată cifrele, nu „Fără date”.
  const q = poarta({ deschisa: null });
  assert.equal(faraTablou(q), false);
  assert.equal(textLipsa(q)?.text, "Lipsesc 2");
});

test("cifrele porții nu arată niciodată „NaN”, o cifră negativă imposibilă sau „-0”", () => {
  for (const n of [Number.NaN, Number.POSITIVE_INFINITY, Number.NEGATIVE_INFINITY, -1]) {
    assert.equal(textSosiri({ fel: "valoare", n }), "–", String(n));
    assert.deepEqual(textAngajati(poarta({ prezenti: n, necesari: n })), { text: "– / –", eticheta: "angajați, din necesari" });
    assert.equal(linieCoada(poarta({ coada: n, asteptareSec: n, peDrum: n })), "coadă – · așteptare – · – pe drum", String(n));
  }
  assert.equal(textSosiri({ fel: "valoare", n: -0 }), "0");
  assert.deepEqual(textAngajati(poarta({ prezenti: -0, necesari: 9 })).text, "0 / 9");
  // Lipsa își păstrează semnul; o lipsă care nu e număr nu se arată deloc.
  assert.equal(textLipsa(poarta({ lipsa: -0 }))?.text, "Acoperit");
  assert.equal(textLipsa(poarta({ lipsa: -2 }))?.text, "2 în plus");
  assert.equal(textLipsa(poarta({ lipsa: Number.NaN })), null);
  assert.equal(textLipsa(poarta({ lipsa: Number.POSITIVE_INFINITY })), null);
});

test("lipsa se scrie ca orice cifră, cu punct la mii, și se rotunjește la un om întreg înainte de text", () => {
  assert.equal(textLipsa(poarta({ lipsa: 2111 }))?.text, "Lipsesc 2.111");
  assert.equal(textLipsa(poarta({ lipsa: -2111 }))?.text, "2.111 în plus");
  assert.equal(textLipsa(poarta({ lipsa: 1.6 }))?.text, "Lipsesc 2");
  assert.equal(textLipsa(poarta({ lipsa: 1.4 }))?.text, "Lipsește 1");
  assert.equal(textLipsa(poarta({ lipsa: 0.4 }))?.text, "Acoperit");
  assert.equal(textLipsa(poarta({ lipsa: -0.4 }))?.text, "Acoperit");
  assert.equal(textLipsa(poarta({ lipsa: -1.6 }))?.text, "2 în plus");
});

test("acoperit doar cu cei aflați pe drum: „Acoperit cu cei pe drum”", () => {
  // Arena: 9 din 12, 3 pe drum.
  assert.deepEqual(textLipsa(poarta({ necesari: 12, prezenti: 9, peDrum: 3, lipsa: 0 })), { text: "Acoperit cu cei pe drum", ton: "discret" });
  // Și când cei pe drum sunt mai mulți decât trebuie, dar prezenții tot nu ajung.
  assert.equal(textLipsa(poarta({ necesari: 12, prezenti: 9, peDrum: 4, lipsa: -1 }))?.text, "Acoperit cu cei pe drum");
  // Prezenții ajung singuri: rămâne „Acoperit” sau „N în plus”, chiar cu oameni pe drum.
  assert.equal(textLipsa(poarta({ necesari: 12, prezenti: 12, peDrum: 2, lipsa: 0 }))?.text, "Acoperit");
  assert.equal(textLipsa(poarta({ necesari: 12, prezenti: 13, peDrum: 2, lipsa: -1 }))?.text, "1 în plus");
  // Fără nimeni pe drum, lipsa de la backend decide.
  assert.equal(textLipsa(poarta({ necesari: 12, prezenti: 9, peDrum: 0, lipsa: 0 }))?.text, "Acoperit");
});

test("„prea puțini” și „fără date” sunt cuvinte, nu cifre; liniuța și numerele sunt cifre", () => {
  assert.equal(esteCuvant("prea puțini"), true);
  assert.equal(esteCuvant("fără date"), true);
  assert.equal(esteCuvant("860"), false);
  assert.equal(esteCuvant("10.234 / 12.345"), false);
  assert.equal(esteCuvant("–"), false);
  assert.equal(esteCuvant("– / –"), false);
});

test("o lipsă de −0,4 se rotunjește la 0: „Acoperit”, nu „0 în plus”", () => {
  assert.equal(textLipsa(poarta({ lipsa: -0.4, prezenti: 3, necesari: 3, peDrum: 0 }))?.text, "Acoperit");
});
