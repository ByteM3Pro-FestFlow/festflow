import assert from "node:assert/strict";
import { test } from "node:test";
import { TABLOU_PROBA } from "./date-test.ts";
import {
  UNITATE_LIPSA,
  ZBOR_GOL,
  butoane,
  chipuri,
  creeazaZbor,
  esteAngajati,
  eticheta,
  etichetaActiune,
  filtreaza,
  locDecizie,
  numarAsteapta,
  porneste,
  randuriRezultat,
  stareDecizie,
  termina,
  tintaFocus,
  textAngajati,
  textEticheta,
  textOameni,
  textValoare,
  titluRezultat,
  vizibila,
  eroareDecizie,
} from "./flux.ts";
import { textCifra, textProcent, textSecunde } from "./text.ts";
import type { Actiune, CeasSerii, Decizie, Dovada, Raspuns, Rezultat, StareActiune } from "./tipuri.ts";

const actiune = (stare: StareActiune, extra: Partial<Actiune> = {}, i = 0): Actiune => ({
  id: `a${i}`,
  fel: "muta_angajati",
  text: `Acțiunea ${i}`,
  treapta: "cu_accept",
  stare,
  loc: null,
  sePoateAnula: false,
  ...extra,
});

const decizie = (actiuni: Actiune[], extra: Partial<Decizie> = {}): Decizie => ({
  id: "d",
  laOra: "21:40",
  declansator: "Sosiri în creștere",
  rezumat: "Mută 4 angajați",
  motiv: "Sosesc mulți.",
  dovezi: [],
  actiuni,
  rezultat: null,
  simulat: true,
  fel: "actiune",
  ...extra,
});

const cu = (...stari: StareActiune[]) => decizie(stari.map((s, i) => actiune(s, {}, i)));
const text = (d: Decizie) => textEticheta(eticheta(d));

// Termenul unei propuneri: mereu ora serii la care expiră, plus cât timp real mai are omul, din ceasul serii.
// 18:40 UTC este 21:40 la București, în iulie.
const EXPIRA = Date.UTC(2025, 6, 12, 18, 40);
const ceasLa = (minuteInainte: number, viteza: number, merge = true): CeasSerii => ({ acumMs: EXPIRA - minuteInainte * 60_000, viteza, merge });
const propusa = (laMs = EXPIRA, i = 0) => actiune("propusa", { expiraLaMs: laMs }, i);

// Criteriul 1: fiecare stare, cu eticheta și butoanele din tabel.
test("o propunere așteaptă acceptul, cu ora la care expiră, și oferă Acceptă și Respinge", () => {
  const d = decizie([propusa()]);
  assert.equal(text(d), "Așteaptă acceptul · expiră la 21:40");
  assert.equal(eticheta(d).ton, "accent");
  assert.equal(eticheta(d).text, "Așteaptă acceptul");
  assert.deepEqual(butoane(d), { accepta: true, respinge: true, anuleaza: false });
});

test("termenul spune și timpul real rămas, după viteza serii: sub 90 s în secunde, altfel în minute întregi", () => {
  const d = decizie([propusa()]);
  const cu = (c: CeasSerii | null) => textEticheta(eticheta(d, c));
  // 40 de minute ale serii înainte de termen.
  assert.equal(cu(ceasLa(40, 1)), "Așteaptă acceptul · expiră la 21:40 · în circa 40 min");
  assert.equal(cu(ceasLa(40, 24)), "Așteaptă acceptul · expiră la 21:40 · în circa 1 min", "100 s reale");
  assert.equal(cu(ceasLa(40, 72)), "Așteaptă acceptul · expiră la 21:40 · în circa 34 s", "33,3 s reale");
  assert.equal(cu(ceasLa(1, 1)), "Așteaptă acceptul · expiră la 21:40 · în circa 60 s");
  assert.equal(cu(ceasLa(1.5, 1)), "Așteaptă acceptul · expiră la 21:40 · în circa 1 min", "90 s fix trece la minute");
  assert.equal(cu(ceasLa(3.99, 1)), "Așteaptă acceptul · expiră la 21:40 · în circa 3 min", "rotunjit în jos");
  // Ceasul stă, nu se știe, sau termenul a trecut fără ca serverul să spună altceva.
  assert.equal(cu(ceasLa(40, 24, false)), "Așteaptă acceptul · expiră la 21:40 · ceasul serii stă");
  assert.equal(cu(null), "Așteaptă acceptul · expiră la 21:40");
  assert.equal(cu({ acumMs: EXPIRA, viteza: 0, merge: true }), "Așteaptă acceptul · expiră la 21:40", "viteza nu se știe");
  assert.equal(cu(ceasLa(0, 1)), "Așteaptă acceptul · expiră la 21:40 · acum");
  assert.equal(cu(ceasLa(-2, 72)), "Așteaptă acceptul · expiră la 21:40 · acum");
});

test("o propunere fără termen nu spune când expiră", () => {
  assert.equal(text(cu("propusa")), "Așteaptă acceptul");
  assert.equal(textEticheta(eticheta(cu("propusa"), ceasLa(5, 1))), "Așteaptă acceptul");
});

test("cu două propuneri, termenul este cel mai apropiat", () => {
  const d = decizie([propusa(EXPIRA + 6 * 60_000, 0), propusa(EXPIRA, 1)]);
  assert.equal(textEticheta(eticheta(d, ceasLa(3, 1))), "Așteaptă acceptul · expiră la 21:40 · în circa 3 min");
});

test("în execuție: „Se aplică”, fără butoane", () => {
  const d = cu("in_executie");
  assert.equal(text(d), "Se aplică");
  assert.equal(eticheta(d).ton, "discret");
  assert.deepEqual(butoane(d), { accepta: false, respinge: false, anuleaza: false });
});

test("aplicată: ora aplicării și Anulează doar dacă o acțiune aplicată se poate anula", () => {
  const anulabila = decizie([actiune("aplicata", { aplicataLa: "21:36", sePoateAnula: true })]);
  assert.equal(text(anulabila), "Aplicată la 21:36");
  assert.equal(eticheta(anulabila).ton, "discret");
  assert.deepEqual(butoane(anulabila), { accepta: false, respinge: false, anuleaza: true });

  const fixa = decizie([actiune("aplicata", { aplicataLa: "21:22" }, 0), actiune("aplicata", { aplicataLa: "21:22" }, 1)]);
  assert.equal(text(fixa), "Aplicată la 21:22");
  assert.deepEqual(butoane(fixa), { accepta: false, respinge: false, anuleaza: false });

  const una = decizie([actiune("aplicata", { aplicataLa: "21:30" }, 0), actiune("aplicata", { aplicataLa: "21:30", sePoateAnula: true }, 1)]);
  assert.equal(butoane(una).anuleaza, true);

  assert.equal(text(cu("aplicata")), "Aplicată", "fără oră, doar starea");
});

test("anulată, respinsă, expirată: etichetele lor, fără butoane", () => {
  for (const [s, e] of [
    ["anulata", "Anulată"],
    ["respinsa", "Respinsă"],
    ["expirata", "Expirată: nu a fost acceptată la timp"],
  ] as const) {
    const d = cu(s);
    assert.equal(text(d), e);
    assert.equal(eticheta(d).ton, "discret", s);
    assert.deepEqual(butoane(d), { accepta: false, respinge: false, anuleaza: false }, s);
  }
});

test("refuzată spune limita, iar fără motiv doar „Refuzată”; eșuată spune că simulatorul nu a răspuns", () => {
  const cuMotiv = decizie([actiune("refuzata", { motivRefuz: "Regula: Berăria rămâne cu 3 angajați." })]);
  assert.equal(text(cuMotiv), "Refuzată: Regula: Berăria rămâne cu 3 angajați.");
  assert.equal(eticheta(cuMotiv).ton, "eroare");
  assert.equal(text(cu("refuzata")), "Refuzată");
  assert.equal(text(cu("esuata")), "Eșuată: simulatorul nu a răspuns");
  assert.equal(eticheta(cu("esuata")).ton, "eroare");
  for (const d of [cuMotiv, cu("refuzata"), cu("esuata")]) assert.deepEqual(butoane(d), { accepta: false, respinge: false, anuleaza: false });
});

test("eticheta unei singure acțiuni folosește același tabel", () => {
  assert.equal(textEticheta(etichetaActiune(propusa(), ceasLa(2, 1))), "Așteaptă acceptul · expiră la 21:40 · în circa 2 min");
  assert.equal(textEticheta(etichetaActiune(actiune("aplicata", { aplicataLa: "21:10" }))), "Aplicată la 21:10");
  assert.equal(textEticheta(etichetaActiune(actiune("refuzata", { motivRefuz: "Limita." }))), "Refuzată: Limita.");
});

test("în anulare: „Se anulează”, fără butoane", () => {
  const d = decizie([actiune("in_anulare", { aplicataLa: "21:32", sePoateAnula: true })]);
  assert.equal(text(d), "Se anulează");
  assert.equal(eticheta(d).ton, "discret");
  assert.deepEqual(butoane(d), { accepta: false, respinge: false, anuleaza: false });
  assert.equal(textEticheta(etichetaActiune(actiune("in_anulare"))), "Se anulează");
});

test("o anulare refuzată se spune sub etichetă, iar Anulează revine doar dacă serverul mai permite", () => {
  const refuz = "angajații sunt deja la post.";
  const din = (sePoateAnula: boolean) => decizie([actiune("aplicata", { aplicataLa: "21:22", anulareRefuzata: refuz, sePoateAnula })]);
  assert.equal(text(din(false)), "Aplicată la 21:22");
  assert.equal(eticheta(din(false)).nota, "Anularea a fost refuzată: angajații sunt deja la post.");
  assert.equal(etichetaActiune(din(true).actiuni[0]).nota, "Anularea a fost refuzată: angajații sunt deja la post.");
  assert.deepEqual(butoane(din(false)), { accepta: false, respinge: false, anuleaza: false });
  assert.deepEqual(butoane(din(true)), { accepta: false, respinge: false, anuleaza: true });
  assert.equal(eticheta(decizie([actiune("aplicata", { aplicataLa: "21:22" })])).nota, undefined);
});

// Criteriul 2: ordinea stărilor când acțiunile unei decizii sunt în stări diferite.
test("starea unei decizii urmează ordinea propusa, in_executie, in_anulare, aplicata, anulata, refuzata, esuata, respinsa, expirata", () => {
  assert.equal(stareDecizie(cu("aplicata", "propusa")), "propusa");
  assert.equal(stareDecizie(cu("in_executie", "propusa")), "propusa");
  assert.equal(stareDecizie(cu("propusa", "in_executie")), "propusa");
  assert.equal(stareDecizie(cu("aplicata", "in_executie")), "in_executie");
  assert.equal(stareDecizie(cu("in_anulare", "in_executie")), "in_executie");
  assert.equal(stareDecizie(cu("anulata", "aplicata")), "aplicata");
  assert.equal(stareDecizie(cu("aplicata", "in_anulare")), "in_anulare");
  assert.equal(stareDecizie(cu("anulata", "in_anulare", "esuata")), "in_anulare");
  assert.equal(stareDecizie(cu("esuata", "aplicata")), "aplicata");
  assert.equal(stareDecizie(cu("refuzata", "anulata")), "anulata");
  assert.equal(stareDecizie(cu("esuata", "refuzata")), "refuzata");
  assert.equal(stareDecizie(cu("respinsa", "esuata")), "esuata");
  assert.equal(stareDecizie(cu("expirata", "respinsa")), "respinsa");
  assert.equal(stareDecizie(cu("expirata")), "expirata");
  assert.equal(stareDecizie(cu("expirata", "esuata", "aplicata", "propusa")), "propusa");
  assert.equal(stareDecizie(cu()), null);
});

test("o decizie mixtă primește eticheta și butoanele stării care are întâietate", () => {
  const d = decizie([actiune("esuata", {}, 0), actiune("aplicata", { aplicataLa: "21:36", sePoateAnula: true }, 1)]);
  assert.equal(text(d), "Aplicată la 21:36");
  assert.deepEqual(butoane(d), { accepta: false, respinge: false, anuleaza: true });
  const p = decizie([actiune("aplicata", { aplicataLa: "21:36", sePoateAnula: true }, 0), actiune("propusa", {}, 1)]);
  assert.deepEqual(butoane(p), { accepta: true, respinge: true, anuleaza: false });
});

// Criteriul 6: deciziile fără acțiune și întrebările.
test("„Nicio acțiune” și „Agentul întreabă” nu au butoane", () => {
  const nimic = decizie([], { fel: "fara_actiune" });
  assert.equal(text(nimic), "Nicio acțiune");
  assert.equal(eticheta(nimic).ton, "discret");
  assert.deepEqual(butoane(nimic), { accepta: false, respinge: false, anuleaza: false });
  const intreaba = decizie([], { fel: "intrebare", intrebare: "Pot lăsa Hype Play fără angajați?" });
  assert.equal(text(intreaba), "Agentul întreabă");
  assert.equal(eticheta(intreaba).ton, "discret");
  assert.deepEqual(butoane(intreaba), { accepta: false, respinge: false, anuleaza: false });
  assert.equal(stareDecizie(intreaba), null);
});

test("locul unei decizii vine din prima acțiune care are loc", () => {
  const loc = { fel: "poarta" as const, id: "poarta-vest", nume: "Acces rapid Vest" };
  assert.equal(locDecizie(decizie([actiune("propusa", { loc })])), "Acces rapid Vest");
  assert.equal(locDecizie(decizie([actiune("propusa", {}, 0), actiune("propusa", { loc }, 1)])), "Acces rapid Vest");
  assert.equal(locDecizie(decizie([], { fel: "fara_actiune" })), null);
});

// Criteriul 3: dovezile.
const dovada = (eticheta: string, cifra: Dovada["cifra"], vizitatori: boolean, unitate?: string): Dovada => ({
  eticheta,
  cifra,
  unitate,
  vizitatori,
  laOra: "21:39",
  sursa: "Telefoanele din zonă",
});

test("cardul arată primele trei dovezi, în ordinea lor; o cifră ascunsă e „prea puțini”, una lipsă „–”", () => {
  const d = decizie([], {
    dovezi: [
      dovada("Sosesc în 15 min", { fel: "valoare", n: 860 }, true),
      dovada("Angajați prezenți", { fel: "valoare", n: 3 }, false, "angajați"),
      dovada("La Acces rapid Est", { fel: "ascuns" }, true),
      dovada("Așteptarea", { fel: "lipsa" }, false, "min"),
      dovada("Încărcarea", { fel: "valoare", n: 86 }, false, "%"),
    ],
  });
  assert.deepEqual(
    chipuri(d).map((c) => [c.eticheta, c.valoare, c.laOra]),
    [
      ["Sosesc în 15 min", "860", "21:39"],
      ["Angajați prezenți", "3 angajați", "21:39"],
      ["La Acces rapid Est", "prea puțini", "21:39"],
    ],
  );
  assert.equal(chipuri(d)[1].angajati, true);
  assert.equal(chipuri(d)[0].angajati, false);
  assert.equal(chipuri(decizie([], { dovezi: d.dovezi.slice(0, 2) })).length, 2);
});

test("o cifră despre vizitatori sub 10 e „prea puțini” oricare ar fi unitatea; una operațională nu se ascunde", () => {
  for (const unitate of ["vizitatori", "persoane", "oameni", undefined])
    for (let n = 1; n <= 9; n++) assert.equal(textValoare({ fel: "valoare", n }, unitate, true), "prea puțini", `${n} ${unitate}`);
  assert.equal(textValoare({ fel: "valoare", n: 5 }, undefined, false), "5");
  assert.equal(textValoare({ fel: "valoare", n: 5 }, "angajați", false), "5 angajați");
  assert.equal(textValoare({ fel: "valoare", n: 5 }, "linii", false), "5 linii");
  assert.equal(textValoare({ fel: "ascuns" }, undefined, true), "prea puțini");
  assert.equal(textValoare({ fel: "ascuns" }, "oameni", true), "prea puțini");
  assert.equal(textValoare({ fel: "lipsa" }, undefined, true), "–");
  assert.equal(textValoare({ fel: "lipsa" }, "angajați", false), "–");
  assert.equal(textValoare({ fel: "valoare", n: 0 }, undefined, true), "0");
  assert.equal(textValoare({ fel: "valoare", n: 10 }, "vizitatori", true), "10 vizitatori");
  assert.equal(textValoare({ fel: "valoare", n: 1240 }, undefined, true), "1.240");
  assert.equal(textValoare({ fel: "valoare", n: 860 }, "oameni", true), "860 de oameni");
  assert.equal(textValoare({ fel: "valoare", n: 3 }, "angajați", false), "3 angajați");
  assert.equal(textValoare({ fel: "valoare", n: 1 }, "angajați", false), "1 angajat");
  assert.equal(textValoare({ fel: "valoare", n: 9 }, "min", false), "9 min");
  assert.equal(textValoare({ fel: "valoare", n: 86 }, "%", false), "86%");
  assert.equal(textValoare({ fel: "valoare", n: 95 }, "s", false), "1 min 35 s");
});

test("cifrele ciudate: un număr care nu e finit e „–”, iar −0 e „0”", () => {
  for (const vizitatori of [true, false])
    for (const unitate of [undefined, "angajați", "oameni", "s", "%", "raport", "min"]) {
      for (const n of [NaN, Infinity, -Infinity]) assert.equal(textValoare({ fel: "valoare", n }, unitate, vizitatori), "–", `${n} ${unitate}`);
      assert.match(textValoare({ fel: "valoare", n: -0 }, unitate, vizitatori), /^0/, `-0 ${unitate}`);
    }
  assert.equal(textCifra({ fel: "valoare", n: -0 }), "0");
  assert.equal(textCifra({ fel: "valoare", n: NaN }), "–");
  assert.equal(textCifra({ fel: "valoare", n: Infinity }, "min"), "–");
  assert.equal(textSecunde(NaN), "–");
  assert.equal(textSecunde(Infinity), "–");
  assert.equal(textSecunde(-0), "0 s");
  assert.equal(text(decizie([propusa(NaN)])), "Așteaptă acceptul");
  assert.equal(text(decizie([propusa(Infinity)])), "Așteaptă acceptul");
  assert.equal(textEticheta(eticheta(decizie([propusa(NaN, 0), propusa(EXPIRA, 1)]), ceasLa(3, 1))), "Așteaptă acceptul · expiră la 21:40 · în circa 3 min");
  assert.equal(textEticheta(eticheta(decizie([propusa()]), { acumMs: NaN, viteza: 1, merge: true })), "Așteaptă acceptul · expiră la 21:40");
});

test("în datele de probă, nicio dovadă de pe card nu arată o cifră de vizitatori între 1 și 9 sau 0 pentru una ascunsă", () => {
  for (const d of TABLOU_PROBA.decizii)
    for (const [i, c] of chipuri(d).entries()) {
      const x = d.dovezi[i];
      if (x.cifra.fel === "ascuns") assert.equal(c.valoare, "prea puțini");
      if (x.vizitatori && /^[1-9]$/.test(c.valoare)) assert.fail(`${d.id}: ${c.eticheta} = ${c.valoare}`);
    }
});

// Criteriul 8: pluralul și numerele.
test("angajați, cu regulile pluralului în română", () => {
  const asteptat: [number, string][] = [
    [0, "0 angajați"],
    [1, "1 angajat"],
    [2, "2 angajați"],
    [19, "19 angajați"],
    [20, "20 de angajați"],
    [21, "21 de angajați"],
    [100, "100 de angajați"],
    [101, "101 angajați"],
    [119, "119 angajați"],
    [120, "120 de angajați"],
    [860, "860 de angajați"],
    [1240, "1.240 de angajați"],
  ];
  for (const [n, t] of asteptat) assert.equal(textAngajati(n), t);
});

test("oameni, cu aceleași reguli", () => {
  const asteptat: [number, string][] = [
    [0, "0 oameni"],
    [1, "1 om"],
    [2, "2 oameni"],
    [19, "19 oameni"],
    [20, "20 de oameni"],
    [21, "21 de oameni"],
    [100, "100 de oameni"],
    [101, "101 oameni"],
    [119, "119 oameni"],
    [120, "120 de oameni"],
    [860, "860 de oameni"],
    [1240, "1.240 de oameni"],
  ];
  for (const [n, t] of asteptat) assert.equal(textOameni(n), t);
});

test("secundele: sub un minut „N s”, apoi „N min” sau „N min S s”", () => {
  assert.equal(textSecunde(59), "59 s");
  assert.equal(textSecunde(60), "1 min");
  assert.equal(textSecunde(95), "1 min 35 s");
  assert.equal(textSecunde(600), "10 min");
});

test("o parte din 1 se arată ca procent întreg, tăiat spre zero, la fel peste tot (problema 331)", () => {
  assert.equal(textValoare({ fel: "valoare", n: 0.94 }, "raport", false), "94%");
  assert.equal(textValoare({ fel: "valoare", n: 0.29 }, "raport", false), "29%", "0,29 × 100 = 28,999…");
  assert.equal(textValoare({ fel: "valoare", n: 0.995 }, "raport", false), "99%");
  assert.equal(textValoare({ fel: "valoare", n: -0.054 }, "raport", false), "−5%");
  assert.equal(textValoare({ fel: "valoare", n: -0.29 }, "raport", false), "−29%");
  assert.equal(textProcent(0.995), "99%", "banda scorului, aceeași regulă");
  assert.equal(textProcent(0.29), "29%");
  assert.equal(textProcent(1.2), "100%", "banda scorului nu trece de 100%");
});

test("verdictul se judecă pe cifrele afișate: două texte la fel dau „la fel” (problema 331)", () => {
  const rand = (inainte: number, dupa: number, unitate: string, maiBine: "scade" | "creste") =>
    randuriRezultat({
      masuratLa: "21:50",
      randuri: [{ eticheta: "X", inainte: { fel: "valoare", n: inainte }, dupa: { fel: "valoare", n: dupa }, unitate, maiBine, vizitatori: false }],
    })[0];
  assert.equal(rand(0.941, 0.944, "raport", "creste").text, "X 94% → 94%, la fel");
  assert.equal(rand(0.941, 0.944, "raport", "scade").sens, "la fel");
  assert.equal(rand(95.4, 95.2, "s", "scade").text, "X 1 min 35 s → 1 min 35 s, la fel");
  assert.equal(rand(120.2, 119.6, "s", "scade").text, "X 2 min → 2 min, la fel");
  // 0,938 se vede 93%, 0,944 se vede 94%: diferite, deci verdict.
  assert.equal(rand(0.938, 0.944, "raport", "creste").text, "X 93% → 94%, mai bine");
  assert.equal(rand(3, 1, "angajați", "scade").text, "X 3 angajați → 1 angajat, mai bine");
  assert.equal(rand(1, 3, "angajați", "scade").sens, "mai rău");
});

// Rezultatul după 10 minute.
type Rand = Rezultat["randuri"][number];
const rand = (eticheta: string, inainte: Rand["inainte"], dupa: Rand["dupa"], vizitatori: boolean, extra: Partial<Rand> = {}): Rand => ({
  eticheta,
  inainte,
  dupa,
  vizitatori,
  ...extra,
});
const v = (n: number) => ({ fel: "valoare" as const, n });

const rezultat: Rezultat = {
  masuratLa: "21:50",
  randuri: [
    rand("Așteptarea la poartă", v(9), v(3), false, { unitate: "min", maiBine: "scade" }),
    rand("La coadă", v(420), v(510), true, { maiBine: "scade" }),
    rand("Angajați la poartă", v(5), v(9), false, { unitate: "angajați", maiBine: "creste" }),
    rand("Sosesc în 15 min", v(860), v(640), true),
    rand("În Hype Play", { fel: "ascuns" }, v(120), true, { maiBine: "creste" }),
    rand("Încărcarea", v(80), v(80), false, { unitate: "%", maiBine: "scade" }),
  ],
};

test("rezultatul: „înainte → după”, cu „mai bine” sau „mai rău” doar când se știe sensul și cifra s-a mișcat", () => {
  assert.equal(titluRezultat(rezultat), "După 10 minute (21:50)");
  assert.deepEqual(
    randuriRezultat(rezultat).map((r) => r.text),
    [
      "Așteptarea la poartă 9 min → 3 min, mai bine",
      "La coadă 420 → 510, mai rău",
      "Angajați la poartă 5 angajați → 9 angajați, mai bine",
      "Sosesc în 15 min 860 → 640",
      "În Hype Play prea puțini → 120",
      "Încărcarea 80% → 80%, la fel",
    ],
  );
  const [primul, , angajati] = randuriRezultat(rezultat);
  assert.deepEqual([primul.inainte, primul.dupa, primul.sens], ["9 min", "3 min", "mai bine"]);
  assert.equal(angajati.angajati, true);
  assert.equal(primul.angajati, false);
});

test("sensul se judecă doar din ce vede omul: o cifră ascunsă, sub 10 sau lipsă nu primește verdict", () => {
  const sensuri = (randuri: Rand[]) => randuriRezultat({ masuratLa: "21:50", randuri }).map((r) => [r.text, r.sens]);
  for (const maiBine of ["scade", "creste"] as const)
    assert.deepEqual(
      sensuri([
        rand("La coadă", v(4), v(3), true, { maiBine }),
        rand("La coadă", v(5), v(12), true, { maiBine }),
        rand("La coadă", v(12), v(5), true, { maiBine }),
        rand("La coadă", { fel: "ascuns" }, v(20), true, { maiBine }),
        rand("La coadă", { fel: "lipsa" }, v(20), true, { maiBine }),
        rand("La coadă", v(20), { fel: "lipsa" }, true, { maiBine }),
        rand("La coadă", v(NaN), v(20), true, { maiBine }),
      ]),
      [
        ["La coadă prea puțini → prea puțini", null],
        ["La coadă prea puțini → 12", null],
        ["La coadă 12 → prea puțini", null],
        ["La coadă prea puțini → 20", null],
        ["La coadă – → 20", null],
        ["La coadă 20 → –", null],
        ["La coadă – → 20", null],
      ],
      maiBine,
    );
  assert.deepEqual(sensuri([rand("La coadă", v(20), v(12), true, { maiBine: "scade" })]), [["La coadă 20 → 12, mai bine", "mai bine"]]);
  // O cifră operațională sub 10 se vede, deci are verdict.
  assert.deepEqual(sensuri([rand("Angajați", v(5), v(9), false, { maiBine: "creste" })]), [["Angajați 5 → 9, mai bine", "mai bine"]]);
});

// Criteriul 7: filtrul.
test("filtrul „Așteaptă acceptul” păstrează doar deciziile cu o acțiune propusă, iar numărul e al lor", () => {
  const d = [
    { ...cu("propusa"), id: "p1" },
    { ...cu("aplicata", "propusa"), id: "p2" },
    { ...cu("aplicata"), id: "x1" },
    { ...decizie([], { fel: "intrebare", intrebare: "?" }), id: "x2" },
    { ...decizie([], { fel: "fara_actiune" }), id: "x3" },
  ];
  assert.deepEqual(
    filtreaza(d, "asteapta").map((x) => x.id),
    ["p1", "p2"],
  );
  assert.deepEqual(
    filtreaza(d, "toate").map((x) => x.id),
    ["p1", "p2", "x1", "x2", "x3"],
  );
  assert.equal(numarAsteapta(d), 2);
  assert.equal(numarAsteapta(d.slice(2)), 0);
  assert.deepEqual(filtreaza(d.slice(2), "asteapta"), []);
  assert.equal(numarAsteapta(TABLOU_PROBA.decizii), 1);
});

// Criteriul 4: o singură comandă în zbor pentru o decizie.
test("o comandă pornită blochează a doua pentru aceeași decizie, dar nu pentru alta", () => {
  const a = porneste(ZBOR_GOL, "d1", "accepta");
  assert.deepEqual(a.inZbor, { d1: "accepta" });
  assert.equal(porneste(a, "d1", "accepta"), a, "al doilea clic nu schimbă nimic");
  assert.equal(porneste(a, "d1", "respinge"), a, "nici alt buton al aceleiași decizii");
  const b = porneste(a, "d2", "anuleaza");
  assert.deepEqual(b.inZbor, { d1: "accepta", d2: "anuleaza" });
});

test("terminarea eliberează decizia; un eșec lasă mesajul până la următoarea comandă", () => {
  const a = termina(porneste(ZBOR_GOL, "d1", "accepta"), "d1", { ok: false, mesaj: "Decizia nu mai așteaptă acceptul." });
  assert.deepEqual(a.inZbor, {});
  assert.deepEqual(a.erori, { d1: { mesaj: "Decizia nu mai așteaptă acceptul." } });
  const b = porneste(a, "d1", "respinge");
  assert.deepEqual(b.erori, {}, "o nouă comandă șterge mesajul");
  const c = termina(b, "d1", { ok: true });
  assert.deepEqual(c, { inZbor: {}, erori: {} });
  assert.equal(termina(c, "d1", { ok: true }), c, "o decizie care nu era în zbor nu schimbă nimic");
});

test("o comandă la care omul renunță în fereastra PIN-ului: decizia e liberă, fără niciun mesaj", () => {
  const a = termina(porneste(ZBOR_GOL, "d1", "accepta"), "d1", { ok: false, mesaj: "", anulat: true });
  assert.deepEqual(a, { inZbor: {}, erori: {} });
});

test("două clicuri rapide trimit o singură comandă; cât e în zbor, decizia e blocată", async () => {
  const z = creeazaZbor();
  let trimise = 0;
  let raspunde: (r: Raspuns) => void = () => {};
  const comanda = () => {
    trimise++;
    return new Promise<Raspuns>((r) => (raspunde = r));
  };
  let anunturi = 0;
  const opreste = z.abonare(() => anunturi++);
  const primul = z.ruleaza("d1", "accepta", comanda);
  const alDoilea = z.ruleaza("d1", "accepta", comanda);
  const altButon = z.ruleaza("d1", "respinge", comanda);
  assert.equal(trimise, 1);
  assert.equal(await alDoilea, null);
  assert.equal(await altButon, null);
  assert.deepEqual(z.stare().inZbor, { d1: "accepta" });
  raspunde({ ok: false, mesaj: "Nu a mers." });
  assert.deepEqual(await primul, { ok: false, mesaj: "Nu a mers." });
  assert.deepEqual(z.stare(), { inZbor: {}, erori: { d1: { mesaj: "Nu a mers." } } });
  assert.equal(anunturi, 2, "un anunț la pornire și unul la terminare");
  // După eșec, butoanele sunt din nou active: a treia comandă pleacă.
  const alTreilea = z.ruleaza("d1", "accepta", async () => ({ ok: true }));
  assert.deepEqual(await alTreilea, { ok: true });
  assert.deepEqual(z.stare(), { inZbor: {}, erori: {} });
  opreste();
});

test("o comandă care aruncă o eroare eliberează decizia și spune că nu a ajuns", async () => {
  const z = creeazaZbor();
  const r = await z.ruleaza("d1", "anuleaza", async () => {
    throw new Error("rețea");
  });
  assert.equal(r?.ok, false);
  assert.deepEqual(z.stare().inZbor, {});
  assert.ok(z.stare().erori.d1);
});

// Focusul nu ajunge niciodată pe <body>: primul element care mai există din lista de rezervă.
test("focusul merge pe card, apoi pe titlul inspectorului, apoi pe filtru", () => {
  const exista = (ids: string[]) => (id: string) => ids.includes(id);
  const lant = ["card", "inspector", "filtru"];
  assert.equal(tintaFocus(lant, exista(["card", "inspector", "filtru"])), "card");
  assert.equal(tintaFocus(lant, exista(["inspector", "filtru"])), "inspector", "cardul a ieșit din listă");
  assert.equal(tintaFocus(lant, exista(["filtru"])), "filtru", "inspectorul e închis");
  assert.equal(tintaFocus(lant, exista([])), null);
});

// Cifrele cu semn: `GateStaffingRow.gap` e negativ când sunt angajați în plus, iar `Evidence.value` și cifrele
// rezultatului nu au minim. Un număr negativ finit e o cifră ca oricare: cu semnul minus adevărat (U+2212) și în verdict.
test("o cifră negativă se arată cu semnul minus, în orice unitate", () => {
  // Dovada `gate.gap`, în angajați: doi în plus.
  assert.equal(textValoare({ fel: "valoare", n: -2 }, "angajați", false), "−2 angajați");
  assert.equal(textValoare({ fel: "valoare", n: -1 }, "angajați", false), "−1 angajat");
  assert.equal(textValoare({ fel: "valoare", n: -20 }, "angajați", false), "−20 de angajați");
  // Fără unitate (`count`), culoare și o unitate necunoscută panoului.
  assert.equal(textValoare({ fel: "valoare", n: -3 }, undefined, false), "−3");
  assert.equal(textValoare({ fel: "valoare", n: -1 }, "culoare", false), "−1 culoar");
  assert.equal(textValoare({ fel: "valoare", n: -2 }, "culoare", false), "−2 culoare");
  assert.equal(textValoare({ fel: "valoare", n: -5 }, "min", false), "−5 min");
  assert.equal(textValoare({ fel: "valoare", n: -1240 }, "oameni", false), "−1.240 de oameni");
  assert.equal(textValoare({ fel: "valoare", n: -0.05 }, "raport", false), "−5%");
  assert.equal(textValoare({ fel: "valoare", n: -5 }, "%", false), "−5%");
  assert.equal(textValoare({ fel: "valoare", n: -95 }, "s", false), "−1 min 35 s");
  assert.deepEqual(vizibila({ fel: "valoare", n: -5 }, false), { fel: "valoare", n: -5 });
  assert.equal(textCifra({ fel: "valoare", n: -5 }), "−5");
  assert.equal(textCifra({ fel: "valoare", n: -5 }, "min"), "−5 min");
});

test("lipsa de angajați: un număr negativ se scrie „în plus”, fără minus; verdictul rămâne al cifrelor", () => {
  assert.equal(textValoare({ fel: "valoare", n: 3 }, UNITATE_LIPSA, false), "3 angajați");
  assert.equal(textValoare({ fel: "valoare", n: 0 }, UNITATE_LIPSA, false), "0 angajați");
  assert.equal(textValoare({ fel: "valoare", n: -1 }, UNITATE_LIPSA, false), "1 angajat în plus");
  assert.equal(textValoare({ fel: "valoare", n: -6 }, UNITATE_LIPSA, false), "6 angajați în plus");
  assert.equal(textValoare({ fel: "valoare", n: -20 }, UNITATE_LIPSA, false), "20 de angajați în plus");
  assert.equal(textValoare({ fel: "valoare", n: NaN }, UNITATE_LIPSA, false), "–");
  assert.equal(esteAngajati(UNITATE_LIPSA), true);
  const [scade, creste, laFel] = randuriRezultat({
    masuratLa: "19:55",
    randuri: [
      { eticheta: "Angajați lipsă", inainte: { fel: "valoare", n: 3 }, dupa: { fel: "valoare", n: -6 }, unitate: UNITATE_LIPSA, maiBine: "scade", vizitatori: false },
      { eticheta: "Angajați lipsă", inainte: { fel: "valoare", n: -6 }, dupa: { fel: "valoare", n: -2 }, unitate: UNITATE_LIPSA, maiBine: "scade", vizitatori: false },
      { eticheta: "Angajați lipsă", inainte: { fel: "valoare", n: -2 }, dupa: { fel: "valoare", n: -2 }, unitate: UNITATE_LIPSA, maiBine: "scade", vizitatori: false },
    ],
  });
  assert.equal(scade.text, "Angajați lipsă 3 angajați → 6 angajați în plus, mai bine");
  assert.equal(scade.angajati, true);
  assert.equal(creste.text, "Angajați lipsă 6 angajați în plus → 2 angajați în plus, mai rău");
  assert.equal(laFel.sens, "la fel");
});

test("doar un număr care nu e finit e „–”; −0 este 0", () => {
  for (const unitate of [undefined, "angajați", "oameni", "s", "%", "raport", "culoare", "min"])
    for (const n of [NaN, Infinity, -Infinity]) assert.equal(textValoare({ fel: "valoare", n }, unitate, false), "–", `${n} ${unitate}`);
  assert.equal(textCifra({ fel: "valoare", n: -0 }), "0");
  assert.equal(textValoare({ fel: "valoare", n: -0 }, "raport", false), "0%");
  assert.equal(textValoare({ fel: "valoare", n: -0.001 }, "raport", false), "0%");
  assert.equal(textSecunde(-0), "0 s");
});

test("o cifră despre vizitatori rămâne ascunsă sub 10 și cu semnul minus", () => {
  assert.equal(textValoare({ fel: "valoare", n: -5 }, "oameni", true), "prea puțini");
  assert.equal(textValoare({ fel: "valoare", n: -12 }, "oameni", true), "−12 oameni");
});

test("o cifră negativă intră în verdict ca oricare alta", () => {
  const [lipsa, ocupare, creste] = randuriRezultat({
    masuratLa: "21:50",
    randuri: [
      // `gate.gap`: 2 lipsă → 1 în plus; mai puțin e mai bine.
      { eticheta: "Lipsă la poartă", inainte: { fel: "valoare", n: 2 }, dupa: { fel: "valoare", n: -1 }, unitate: "angajați", maiBine: "scade", vizitatori: false },
      // `zone.occupancy_change`, ca raport: 10% → −5%.
      { eticheta: "Schimbarea ocupării", inainte: { fel: "valoare", n: 0.1 }, dupa: { fel: "valoare", n: -0.05 }, unitate: "raport", maiBine: "scade", vizitatori: false },
      { eticheta: "Culoare libere", inainte: { fel: "valoare", n: -2 }, dupa: { fel: "valoare", n: -1 }, unitate: "culoare", maiBine: "scade", vizitatori: false },
    ],
  });
  assert.equal(lipsa.text, "Lipsă la poartă 2 angajați → −1 angajat, mai bine");
  assert.equal(lipsa.sens, "mai bine");
  assert.equal(ocupare.text, "Schimbarea ocupării 10% → −5%, mai bine");
  assert.equal(creste.text, "Culoare libere −2 culoare → −1 culoar, mai rău");
});

test("culoarele, cu pluralul românesc", () => {
  assert.equal(textValoare({ fel: "valoare", n: 1 }, "culoare", false), "1 culoar");
  assert.equal(textValoare({ fel: "valoare", n: 2 }, "culoare", false), "2 culoare");
  assert.equal(textValoare({ fel: "valoare", n: 20 }, "culoare", false), "20 de culoare");
  assert.equal(textValoare({ fel: "valoare", n: 0 }, "culoare", false), "0 culoare");
});

test("−0 devine 0 în cifra vizibilă (nu doar în text)", () => {
  const v = vizibila({ fel: "valoare", n: -0 }, true);
  assert.ok(v.fel === "valoare" && Object.is(v.n, 0));
  const w = vizibila({ fel: "valoare", n: -0 }, false);
  assert.ok(w.fel === "valoare" && Object.is(w.n, 0));
});

test("F2: mesajul unei comenzi eșuate pleacă de lângă decizie când sosește o revizie mai nouă a ei", () => {
  const z = termina(porneste(ZBOR_GOL, "d1", "accepta"), "d1", { ok: false, mesaj: "Serverul nu a răspuns la timp.", revizie: 10 });
  assert.deepEqual(z.erori, { d1: { mesaj: "Serverul nu a răspuns la timp.", revizie: 10 } });
  const d = (revizie?: number) => ({ id: "d1", ...(revizie !== undefined && { revizie }) }) as Decizie;
  assert.equal(eroareDecizie(z, d(10)), "Serverul nu a răspuns la timp.", "aceeași revizie: mesajul rămâne");
  assert.equal(eroareDecizie(z, d(11)), null, "una mai nouă: mesajul pleacă");
  assert.equal(eroareDecizie(z, d()), "Serverul nu a răspuns la timp.", "fără revizie, nu se poate spune că e mai nouă");
  // Fără revizie la eșec, mesajul rămâne până la comanda următoare.
  const fara = termina(porneste(ZBOR_GOL, "d1", "accepta"), "d1", { ok: false, mesaj: "x" });
  assert.equal(eroareDecizie(fara, d(99)), "x");
  assert.equal(eroareDecizie(ZBOR_GOL, d(1)), null);
});
