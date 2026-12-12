import assert from "node:assert/strict";
import { test } from "node:test";
import { TABLOU_PROBA } from "./date-proba.ts";
import {
  ZBOR_GOL,
  butoane,
  chipuri,
  creeazaZbor,
  eticheta,
  etichetaActiune,
  filtreaza,
  locDecizie,
  numarAsteapta,
  porneste,
  randuriRezultat,
  stareDecizie,
  termina,
  textAngajati,
  textEticheta,
  textOameni,
  textValoare,
  titluRezultat,
} from "./flux.ts";
import { textSecunde } from "./text.ts";
import type { Actiune, Decizie, Dovada, Raspuns, Rezultat, StareActiune } from "./tipuri.ts";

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

// Criteriul 1: fiecare stare, cu eticheta și butoanele din tabel.
test("o propunere așteaptă acceptul, cu termenul ei, și oferă Acceptă și Respinge", () => {
  const d = decizie([actiune("propusa", { expiraInMin: 4 })]);
  assert.equal(text(d), "Așteaptă acceptul · expiră în 4 min");
  assert.equal(eticheta(d).ton, "accent");
  assert.equal(eticheta(d).text, "Așteaptă acceptul");
  assert.deepEqual(butoane(d), { accepta: true, respinge: true, anuleaza: false });
});

test("o propunere fără termen nu spune când expiră; cu termen zero „expiră acum”", () => {
  assert.equal(text(cu("propusa")), "Așteaptă acceptul");
  assert.equal(text(decizie([actiune("propusa", { expiraInMin: 0 })])), "Așteaptă acceptul · expiră acum");
  assert.equal(text(decizie([actiune("propusa", { expiraInMin: -2 })])), "Așteaptă acceptul · expiră acum");
  assert.equal(text(decizie([actiune("propusa", { expiraInMin: 1 })])), "Așteaptă acceptul · expiră în 1 min");
});

test("cu două propuneri, termenul este cel mai apropiat", () => {
  const d = decizie([actiune("propusa", { expiraInMin: 6 }, 0), actiune("propusa", { expiraInMin: 3 }, 1)]);
  assert.equal(text(d), "Așteaptă acceptul · expiră în 3 min");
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
  assert.equal(textEticheta(etichetaActiune(actiune("propusa", { expiraInMin: 2 }))), "Așteaptă acceptul · expiră în 2 min");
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
  assert.equal(stareDecizie(cu("aplicata", "in_executie")), "in_executie");
  assert.equal(stareDecizie(cu("in_anulare", "in_executie")), "in_executie");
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
const dovada = (eticheta: string, cifra: Dovada["cifra"], unitate?: string): Dovada => ({ eticheta, cifra, unitate, laOra: "21:39", sursa: "Telefoanele din zonă" });

test("cardul arată primele trei dovezi, în ordinea lor; o cifră ascunsă e „prea puțini”, una lipsă „–”", () => {
  const d = decizie([], {
    dovezi: [
      dovada("Sosesc în 15 min", { fel: "valoare", n: 860 }),
      dovada("Angajați prezenți", { fel: "valoare", n: 3 }, "angajați"),
      dovada("La Acces rapid Est", { fel: "ascuns" }),
      dovada("Așteptarea", { fel: "lipsa" }, "min"),
      dovada("Încărcarea", { fel: "valoare", n: 86 }, "%"),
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

test("o cifră despre vizitatori nu se arată niciodată între 1 și 9, iar una ascunsă nu e 0", () => {
  assert.equal(textValoare({ fel: "ascuns" }), "prea puțini");
  assert.equal(textValoare({ fel: "ascuns" }, "oameni"), "prea puțini");
  assert.equal(textValoare({ fel: "lipsa" }), "–");
  assert.equal(textValoare({ fel: "lipsa" }, "angajați"), "–");
  for (let n = 1; n <= 9; n++) {
    assert.equal(textValoare({ fel: "valoare", n }), "prea puțini", `${n}`);
    assert.equal(textValoare({ fel: "valoare", n }, "oameni"), "prea puțini", `${n} oameni`);
  }
  assert.equal(textValoare({ fel: "valoare", n: 0 }), "0");
  assert.equal(textValoare({ fel: "valoare", n: 1240 }), "1.240");
  assert.equal(textValoare({ fel: "valoare", n: 860 }, "oameni"), "860 de oameni");
  // Cifrele care nu numără vizitatori rămân cum sunt.
  assert.equal(textValoare({ fel: "valoare", n: 3 }, "angajați"), "3 angajați");
  assert.equal(textValoare({ fel: "valoare", n: 1 }, "angajați"), "1 angajat");
  assert.equal(textValoare({ fel: "valoare", n: 9 }, "min"), "9 min");
  assert.equal(textValoare({ fel: "valoare", n: 86 }, "%"), "86%");
  assert.equal(textValoare({ fel: "valoare", n: 95 }, "s"), "1 min 35 s");
});

test("în datele de probă, nicio dovadă de pe card nu arată o cifră de vizitatori între 1 și 9 sau 0 pentru una ascunsă", () => {
  for (const d of TABLOU_PROBA.decizii)
    for (const c of chipuri(d)) {
      const ascunsa = d.dovezi.find((x) => x.eticheta === c.eticheta)?.cifra.fel === "ascuns";
      if (ascunsa) assert.equal(c.valoare, "prea puțini");
      if (!c.angajati && /^[1-9]$/.test(c.valoare)) assert.fail(`${d.id}: ${c.eticheta} = ${c.valoare}`);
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

test("o parte din 1 se arată ca procent", () => {
  assert.equal(textValoare({ fel: "valoare", n: 0.94 }, "raport"), "94%");
});

// Rezultatul după 10 minute.
const rezultat: Rezultat = {
  masuratLa: "21:50",
  randuri: [
    { eticheta: "Așteptarea la poartă", inainte: { fel: "valoare", n: 9 }, dupa: { fel: "valoare", n: 3 }, unitate: "min", maiBine: "scade" },
    { eticheta: "La coadă", inainte: { fel: "valoare", n: 420 }, dupa: { fel: "valoare", n: 510 }, maiBine: "scade" },
    { eticheta: "Angajați la poartă", inainte: { fel: "valoare", n: 5 }, dupa: { fel: "valoare", n: 9 }, unitate: "angajați", maiBine: "creste" },
    { eticheta: "Sosesc în 15 min", inainte: { fel: "valoare", n: 860 }, dupa: { fel: "valoare", n: 640 } },
    { eticheta: "În Hype Play", inainte: { fel: "ascuns" }, dupa: { fel: "valoare", n: 120 }, maiBine: "creste" },
    { eticheta: "Încărcarea", inainte: { fel: "valoare", n: 80 }, dupa: { fel: "valoare", n: 80 }, unitate: "%", maiBine: "scade" },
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
      "Încărcarea 80% → 80%",
    ],
  );
  const [primul, , angajati] = randuriRezultat(rezultat);
  assert.deepEqual([primul.inainte, primul.dupa, primul.sens], ["9 min", "3 min", "mai bine"]);
  assert.equal(angajati.angajati, true);
  assert.equal(primul.angajati, false);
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
  assert.deepEqual(a.erori, { d1: "Decizia nu mai așteaptă acceptul." });
  const b = porneste(a, "d1", "respinge");
  assert.deepEqual(b.erori, {}, "o nouă comandă șterge mesajul");
  const c = termina(b, "d1", { ok: true });
  assert.deepEqual(c, { inZbor: {}, erori: {} });
  assert.equal(termina(c, "d1", { ok: true }), c, "o decizie care nu era în zbor nu schimbă nimic");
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
  assert.deepEqual(z.stare(), { inZbor: {}, erori: { d1: "Nu a mers." } });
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
