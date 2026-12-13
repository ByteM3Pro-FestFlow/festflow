import assert from "node:assert/strict";
import { test } from "node:test";
import { CONVERSATIE_GOALA, type Conversatie, type EvChat, LIMITA_RASPUNS, deTrimis, laLimita, pasChat, poateReincerca, textNumarator } from "./chat.ts";

const ID = "6b1f0c52-7d3e-4a2b-9c41-0e5f8a7d2b90";
const pasi = (c: Conversatie, ...ev: EvChat[]) => ev.reduce(pasChat, c);
const delta = (id: number, text: string): EvChat => ({ fel: "flux", id, mesaj: { fel: "delta", text } });
const gata = (id: number, decizii: string[] = []): EvChat => ({ fel: "flux", id, mesaj: { fel: "gata", decizii } });

/** O conversație cu `n` schimburi încheiate. */
function cuSchimburi(n: number) {
  let c = CONVERSATIE_GOALA;
  for (let i = 0; i < n; i++) {
    c = pasChat(c, { fel: "trimite", text: `Întrebarea ${i}` });
    const id = c.inZbor!;
    c = pasi(c, delta(id, `Răspunsul ${i}`), gata(id));
  }
  return c;
}

test("trimite: un schimb nou care așteaptă, cu întrebarea fără spațiile de la capete", () => {
  const c = pasChat(CONVERSATIE_GOALA, { fel: "trimite", text: "  De ce ai mutat oameni?\n" });
  assert.equal(c.schimburi.length, 1);
  assert.equal(c.schimburi[0].intrebare, "De ce ai mutat oameni?");
  assert.equal(c.schimburi[0].stare, "asteapta");
  assert.equal(c.inZbor, c.schimburi[0].id);
  assert.deepEqual(deTrimis(c), [{ rol: "om", text: "De ce ai mutat oameni?" }]);
});

test("un text gol sau doar spații, ori prea lung, nu se trimite", () => {
  for (const text of ["", "   ", "\n\t ", "x".repeat(4001)]) assert.equal(pasChat(CONVERSATIE_GOALA, { fel: "trimite", text }), CONVERSATIE_GOALA, JSON.stringify(text).slice(0, 20));
  assert.equal(pasChat(CONVERSATIE_GOALA, { fel: "trimite", text: "x".repeat(4000) }).schimburi.length, 1);
});

test("un singur răspuns în zbor: al doilea „trimite” nu face nimic", () => {
  const c = pasChat(CONVERSATIE_GOALA, { fel: "trimite", text: "a" });
  assert.equal(pasChat(c, { fel: "trimite", text: "b" }), c);
});

test("delta: scrie; done: gata, cu deciziile citate; istoricul are doar schimburile încheiate", () => {
  let c = pasChat(CONVERSATIE_GOALA, { fel: "trimite", text: "Unde lipsesc oameni?" });
  const id = c.inZbor!;
  c = pasi(c, delta(id, "La Vest "), delta(id, "lipsesc doi."));
  assert.equal(c.schimburi[0].stare, "scrie");
  assert.equal(c.schimburi[0].raspuns, "La Vest lipsesc doi.");
  c = pasChat(c, gata(id, [ID, ID]));
  assert.equal(c.schimburi[0].stare, "gata");
  assert.deepEqual(c.schimburi[0].decizii, [ID]);
  assert.equal(c.inZbor, null);

  c = pasChat(c, { fel: "trimite", text: "Și la Est?" });
  assert.deepEqual(deTrimis(c), [
    { rol: "om", text: "Unde lipsesc oameni?" },
    { rol: "agent", text: "La Vest lipsesc doi." },
    { rol: "om", text: "Și la Est?" },
  ]);
});

test("schimburile oprite, eșuate sau indisponibile rămân pe ecran, dar nu intră în istoric", () => {
  let c = CONVERSATIE_GOALA;
  c = pasChat(c, { fel: "trimite", text: "unu" });
  c = pasi(c, delta(c.inZbor!, "ceva"), { fel: "opreste" });
  assert.equal(c.schimburi[0].stare, "oprit");
  assert.equal(c.schimburi[0].raspuns, "ceva");
  c = pasChat(c, { fel: "trimite", text: "doi" });
  c = pasi(c, delta(c.inZbor!, "parțial"), { fel: "rupt", id: c.inZbor! });
  assert.equal(c.schimburi[1].stare, "esuat");
  c = pasChat(c, { fel: "trimite", text: "trei" });
  c = pasChat(c, { fel: "indisponibil", id: c.inZbor! });
  assert.equal(c.schimburi[2].stare, "indisponibil");
  c = pasChat(c, { fel: "trimite", text: "patru" });
  c = pasi(c, delta(c.inZbor!, "da"), gata(c.inZbor!));
  c = pasChat(c, { fel: "trimite", text: "cinci" });
  assert.deepEqual(deTrimis(c), [
    { rol: "om", text: "patru" },
    { rol: "agent", text: "da" },
    { rol: "om", text: "cinci" },
  ]);
  assert.equal(c.schimburi.length, 5);
});

test("eroarea din flux: „indisponibil” sau „esuat”; textul primit rămâne", () => {
  let c = pasChat(CONVERSATIE_GOALA, { fel: "trimite", text: "a" });
  const id = c.inZbor!;
  c = pasi(c, delta(id, "ab"), { fel: "flux", id, mesaj: { fel: "eroare", cod: "indisponibil" } });
  assert.equal(c.schimburi[0].stare, "indisponibil");
  assert.equal(c.schimburi[0].raspuns, "ab");
  let d = pasChat(CONVERSATIE_GOALA, { fel: "trimite", text: "a" });
  d = pasChat(d, { fel: "flux", id: d.inZbor!, mesaj: { fel: "eroare", cod: "eroare" } });
  assert.equal(d.schimburi[0].stare, "esuat");
});

test("un done fără text și fără regulă propusă este un eșec; cu regulă propusă, nu", () => {
  let c = pasChat(CONVERSATIE_GOALA, { fel: "trimite", text: "a" });
  c = pasChat(c, gata(c.inZbor!));
  assert.equal(c.schimburi[0].stare, "esuat");
  let d = pasChat(CONVERSATIE_GOALA, { fel: "trimite", text: "a" });
  d = pasi(d, { fel: "flux", id: d.inZbor!, mesaj: { fel: "propunere", text: "Regula" } }, gata(d.inZbor!));
  assert.equal(d.schimburi[0].stare, "gata");
});

test("regula propusă se leagă de schimbul în zbor; ultima câștigă", () => {
  let c = pasChat(CONVERSATIE_GOALA, { fel: "trimite", text: "a" });
  const id = c.inZbor!;
  c = pasi(
    c,
    { fel: "flux", id, mesaj: { fel: "propunere", text: "Prima" } },
    { fel: "flux", id, mesaj: { fel: "propunere", text: "A doua" } },
  );
  assert.deepEqual(c.schimburi[0].regula, { text: "A doua", stare: { fel: "propusa" } });
});

test("mesajele de după done, error, oprire sau o conversație nouă se ignoră", () => {
  let c = pasChat(CONVERSATIE_GOALA, { fel: "trimite", text: "a" });
  const id = c.inZbor!;
  c = pasi(c, delta(id, "x"), gata(id));
  const dupa = pasi(c, delta(id, "y"), { fel: "flux", id, mesaj: { fel: "eroare", cod: "eroare" } }, { fel: "rupt", id }, { fel: "indisponibil", id });
  assert.equal(dupa, c);

  let o = pasChat(CONVERSATIE_GOALA, { fel: "trimite", text: "a" });
  const io = o.inZbor!;
  o = pasChat(o, { fel: "opreste" });
  assert.equal(pasChat(o, delta(io, "y")), o);
  assert.equal(pasChat(o, { fel: "opreste" }), o, "fără nimic în zbor, „Oprește” nu schimbă nimic");

  let n = pasChat(CONVERSATIE_GOALA, { fel: "trimite", text: "a" });
  const iN = n.inZbor!;
  n = pasChat(n, { fel: "noua" });
  assert.deepEqual(n.schimburi, []);
  assert.equal(n.inZbor, null);
  assert.equal(pasChat(n, delta(iN, "y")), n);
  // Un schimb nou nu primește id-ul celui vechi.
  n = pasChat(n, { fel: "trimite", text: "b" });
  assert.notEqual(n.inZbor, iN);
});

test("textul arătat are cel mult 20 000 de caractere; peste, răspunsul e eșuat", () => {
  let c = pasChat(CONVERSATIE_GOALA, { fel: "trimite", text: "a" });
  const id = c.inZbor!;
  c = pasi(c, delta(id, "x".repeat(LIMITA_RASPUNS - 1)), delta(id, "yz"));
  assert.equal(c.schimburi[0].raspuns.length, LIMITA_RASPUNS);
  assert.equal(c.schimburi[0].stare, "esuat");
  assert.equal(c.inZbor, null);
  let d = pasChat(CONVERSATIE_GOALA, { fel: "trimite", text: "a" });
  d = pasChat(d, delta(d.inZbor!, "x".repeat(LIMITA_RASPUNS)));
  assert.equal(d.schimburi[0].stare, "scrie", "exact la limită încă merge");
});

test("„Încearcă din nou” doar pe ultimul schimb eșuat sau indisponibil: aceeași întrebare, cu istoricul dinainte", () => {
  let c = cuSchimburi(1);
  c = pasChat(c, { fel: "trimite", text: "doi" });
  const vechi = c.inZbor!;
  c = pasi(c, delta(vechi, "par"), { fel: "rupt", id: vechi });
  assert.ok(poateReincerca(c, vechi));
  c = pasChat(c, { fel: "reincearca" });
  assert.equal(c.schimburi.length, 2);
  assert.notEqual(c.inZbor, vechi);
  assert.equal(c.schimburi[1].intrebare, "doi");
  assert.equal(c.schimburi[1].raspuns, "");
  assert.equal(c.schimburi[1].stare, "asteapta");
  assert.deepEqual(deTrimis(c), [
    { rol: "om", text: "Întrebarea 0" },
    { rol: "agent", text: "Răspunsul 0" },
    { rol: "om", text: "doi" },
  ]);
  // Un mesaj întârziat pentru schimbul înlocuit nu ajunge la cel nou.
  assert.equal(pasChat(c, delta(vechi, "z")), c);

  // Nu pe un schimb încheiat, oprit, sau care nu e ultimul.
  const g = cuSchimburi(1);
  assert.equal(poateReincerca(g, g.schimburi[0].id), false);
  assert.equal(pasChat(g, { fel: "reincearca" }), g);
  let o = pasChat(CONVERSATIE_GOALA, { fel: "trimite", text: "a" });
  o = pasChat(o, { fel: "opreste" });
  assert.equal(pasChat(o, { fel: "reincearca" }), o);
  let doua = pasChat(CONVERSATIE_GOALA, { fel: "trimite", text: "a" });
  doua = pasChat(doua, { fel: "indisponibil", id: doua.inZbor! });
  const primul = doua.schimburi[0].id;
  doua = pasChat(doua, { fel: "trimite", text: "b" });
  doua = pasi(doua, delta(doua.inZbor!, "ok"), gata(doua.inZbor!));
  assert.equal(poateReincerca(doua, primul), false);
  // Cât un răspuns e în zbor, nu se reîncearcă.
  let z = pasChat(CONVERSATIE_GOALA, { fel: "trimite", text: "a" });
  z = pasChat(z, { fel: "rupt", id: z.inZbor! });
  z = pasChat(z, { fel: "reincearca" });
  assert.equal(pasChat(z, { fel: "reincearca" }), z);
});

test("limita: 19 schimburi încheiate încă primesc o întrebare (39 de mesaje), 20 nu", () => {
  const c19 = cuSchimburi(19);
  assert.equal(laLimita(c19), false);
  const t = pasChat(c19, { fel: "trimite", text: "încă una" });
  assert.equal(deTrimis(t)?.length, 39);
  const c20 = cuSchimburi(20);
  assert.equal(laLimita(c20), true);
  assert.equal(pasChat(c20, { fel: "trimite", text: "încă una" }), c20);
  // Schimburile neîncheiate nu se numără.
  let c = pasChat(c19, { fel: "trimite", text: "x" });
  c = pasChat(c, { fel: "opreste" });
  assert.equal(laLimita(c), false);
});

test("conversație nouă golește lista", () => {
  const c = pasChat(cuSchimburi(3), { fel: "noua" });
  assert.deepEqual(c.schimburi, []);
  assert.equal(laLimita(c), false);
});

test("regula propusă: se salvează doar la cerere, cu stările ei", () => {
  let c = pasChat(CONVERSATIE_GOALA, { fel: "trimite", text: "Nu lăsa medicul singur" });
  const id = c.inZbor!;
  c = pasi(c, { fel: "flux", id, mesaj: { fel: "propunere", text: "Regula" } }, delta(id, "Propun o regulă."), gata(id));
  const r = () => c.schimburi[0].regula?.stare;
  assert.deepEqual(r(), { fel: "propusa" });
  // „Salvată” fără „se salvează” înainte nu schimbă nimic.
  assert.equal(pasChat(c, { fel: "regula", id, pas: "salvata" }), c);
  c = pasChat(c, { fel: "regula", id, pas: "salveaza" });
  assert.deepEqual(r(), { fel: "se_salveaza" });
  assert.equal(pasChat(c, { fel: "regula", id, pas: "salveaza" }), c, "al doilea clic nu trimite din nou");
  assert.equal(pasChat(c, { fel: "regula", id, pas: "renunta" }), c, "cât se salvează, nu se renunță");
  c = pasChat(c, { fel: "regula_eroare", id, text: "Sunt deja 20 de reguli." });
  assert.deepEqual(r(), { fel: "eroare", text: "Sunt deja 20 de reguli." });
  c = pasChat(c, { fel: "regula", id, pas: "salveaza" });
  c = pasChat(c, { fel: "regula", id, pas: "salvata" });
  assert.deepEqual(r(), { fel: "salvata" });
  assert.equal(pasChat(c, { fel: "regula", id, pas: "renunta" }), c);

  let d = pasChat(CONVERSATIE_GOALA, { fel: "trimite", text: "a" });
  const i2 = d.inZbor!;
  d = pasi(d, { fel: "flux", id: i2, mesaj: { fel: "propunere", text: "R" } }, { fel: "regula", id: i2, pas: "renunta" });
  assert.deepEqual(d.schimburi[0].regula?.stare, { fel: "renuntat" });
  // O regulă a unui schimb care nu mai există (conversație nouă) se ignoră.
  const n = pasChat(d, { fel: "noua" });
  assert.equal(pasChat(n, { fel: "regula", id: i2, pas: "salvata" }), n);
});

test("numărătorul întrebării apare de la 3 500 de caractere, cu spații la mii", () => {
  assert.equal(textNumarator(3499), "");
  assert.equal(textNumarator(3812), "3 812 / 4 000");
  assert.equal(textNumarator(4000), "4 000 / 4 000");
});
