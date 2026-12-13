import assert from "node:assert/strict";
import { test } from "node:test";
import {
  LIMITA_DELTA_OCTETI,
  LIMITA_LINIE_OCTETI,
  type MesajPanou,
  VIATA,
  cititorSse,
  dinApi,
  dinPanou,
  textSse,
  traducator,
} from "./chat-flux.ts";

const octeti = (s: string) => new TextEncoder().encode(s);
const ID1 = "6b1f0c52-7d3e-4a2b-9c41-0e5f8a7d2b90";
const ID2 = "0d9c3a11-5b7e-4f60-8a21-3c4d5e6f7a80";

/** Trece un text prin cititor bucată cu bucată, tăiat în punctele date (în octeți). */
function citesteTaiat(text: string, taieturi: number[]) {
  const b = octeti(text);
  const c = cititorSse();
  const iesire = [];
  let de = 0;
  for (const t of [...taieturi, b.length]) {
    iesire.push(...c.citeste(b.slice(de, t)));
    de = t;
  }
  iesire.push(...c.termina());
  return iesire;
}

// --- Cititorul SSE ---

test("un mesaj cu nume și date, cu LF sau cu CRLF", () => {
  for (const sep of ["\n", "\r\n", "\r"]) {
    const m = citesteTaiat(`event: delta${sep}data: {"text":"a"}${sep}${sep}`, []);
    assert.deepEqual(m, [{ fel: "mesaj", nume: "delta", date: '{"text":"a"}' }], JSON.stringify(sep));
  }
});

test("liniile tăiate între bucăți, inclusiv un CRLF tăiat între \\r și \\n", () => {
  const text = 'event: delta\r\ndata: {"text":"ab"}\r\n\r\nevent: done\r\ndata: {"decision_ids":[]}\r\n\r\n';
  const asteptat = [
    { fel: "mesaj", nume: "delta", date: '{"text":"ab"}' },
    { fel: "mesaj", nume: "done", date: '{"decision_ids":[]}' },
  ];
  for (let i = 1; i < text.length; i++) assert.deepEqual(citesteTaiat(text, [i]), asteptat, `tăiat la ${i}`);
  // Câte un octet pe bucată.
  assert.deepEqual(citesteTaiat(text, [...Array(text.length).keys()].slice(1)), asteptat);
});

test("o literă de mai mulți octeți tăiată între două bucăți rămâne întreagă", () => {
  const text = 'event: delta\ndata: {"text":"ăîșțâ „Ploaie” ț"}\n\n';
  const b = octeti(text);
  for (let i = 1; i < b.length; i++) {
    const m = citesteTaiat(text, [i]);
    assert.deepEqual(m, [{ fel: "mesaj", nume: "delta", date: '{"text":"ăîșțâ „Ploaie” ț"}' }], `tăiat la octetul ${i}`);
  }
});

test("`data:` cu sau fără spațiu; mai multe linii `data:` se unesc cu \\n", () => {
  assert.deepEqual(citesteTaiat('event: x\ndata:{"a":1}\n\n', []), [{ fel: "mesaj", nume: "x", date: '{"a":1}' }]);
  assert.deepEqual(citesteTaiat("event: x\ndata: a\ndata:b\ndata:  c\n\n", []), [{ fel: "mesaj", nume: "x", date: "a\nb\n c" }]);
});

test("un mesaj fără date nu se trimite; fără nume se numește „message”; câmpurile necunoscute se ignoră", () => {
  assert.deepEqual(citesteTaiat("event: delta\n\n", []), []);
  assert.deepEqual(citesteTaiat("data: 1\n\n", []), [{ fel: "mesaj", nume: "message", date: "1" }]);
  assert.deepEqual(citesteTaiat("id: 3\nretry: 10\nevent: x\nciudat\ndata: 1\n\n", []), [{ fel: "mesaj", nume: "x", date: "1" }]);
});

test("liniile care încep cu `:` sunt semne de viață; mai multe la rând dintr-o bucată fac unul", () => {
  assert.deepEqual(citesteTaiat(": ping\n\n:\n\nevent: x\ndata: 1\n\n:\n", []), [{ fel: "viata" }, { fel: "mesaj", nume: "x", date: "1" }, { fel: "viata" }]);
});

test("un mesaj neterminat la sfârșitul fluxului se aruncă", () => {
  assert.deepEqual(citesteTaiat('event: delta\ndata: {"text":"a"}\n', []), []);
});

// --- Din API spre panou ---

const m = (nume: string, date: unknown) => ({ nume, date: typeof date === "string" ? date : JSON.stringify(date) });

test("delta: doar textul; altceva sau JSON stricat se aruncă", () => {
  assert.deepEqual(dinApi(m("delta", { text: "Bună", secret: "x" })), { fel: "delta", text: "Bună" });
  assert.equal(dinApi(m("delta", { text: 5 })), null);
  assert.equal(dinApi(m("delta", "{nu e json")), null);
  assert.equal(dinApi(m("delta", "[]")), null);
  assert.equal(dinApi(m("delta", { text: "" })), null);
});

test("policy_proposal: un text de 1..280 caractere, altfel se aruncă", () => {
  assert.deepEqual(dinApi(m("policy_proposal", { text: "Nu lăsa punctul medical sub doi oameni.", id: 3 })), {
    fel: "propunere",
    text: "Nu lăsa punctul medical sub doi oameni.",
  });
  assert.deepEqual(dinApi(m("policy_proposal", { text: "x".repeat(280) })), { fel: "propunere", text: "x".repeat(280) });
  assert.equal(dinApi(m("policy_proposal", { text: "x".repeat(281) })), null);
  assert.equal(dinApi(m("policy_proposal", { text: "" })), null);
  assert.equal(dinApi(m("policy_proposal", "nu")), null);
});

test("done: doar id-urile valide; unul stricat devine eroare", () => {
  assert.deepEqual(dinApi(m("done", { decision_ids: [ID1, "../mode", 5, ID2], extra: 1 })), { fel: "gata", decizii: [ID1, ID2] });
  assert.deepEqual(dinApi(m("done", { decision_ids: [] })), { fel: "gata", decizii: [] });
  for (const rau of ["{", "[]", "null", '{"decision_ids":"x"}', "{}"]) assert.deepEqual(dinApi(m("done", rau)), { fel: "eroare", cod: "eroare" }, rau);
});

test("error: agent_unavailable devine „indisponibil”, orice altceva „eroare”; mesajul serverului nu trece", () => {
  assert.deepEqual(dinApi(m("error", { code: "agent_unavailable", message: "SECRET" })), { fel: "eroare", cod: "indisponibil" });
  assert.deepEqual(dinApi(m("error", { code: "model_timeout", message: "SECRET" })), { fel: "eroare", cod: "eroare" });
  assert.deepEqual(dinApi(m("error", "stricat")), { fel: "eroare", cod: "eroare" });
});

test("un nume necunoscut se aruncă", () => {
  assert.equal(dinApi(m("tool_use", { text: "x" })), null);
  assert.equal(dinApi(m("message", { text: "x" })), null);
});

// --- Traducătorul de pe server ---

function traduce(bucati: string[]) {
  const t = traducator();
  let iesire = "";
  let gata = false;
  for (const b of bucati) {
    const r = t.bucata(octeti(b));
    iesire += r.text;
    gata ||= r.gata;
  }
  return { iesire, gata, t };
}

test("traducătorul trimite doar ce înțelege panoul, cu câmpurile lui, și se oprește după done", () => {
  const { iesire, gata } = traduce([
    ': ping\n\nevent: delta\ndata: {"text":"Am mutat ","model":"x"}\n\n',
    'event: thinking\ndata: {"text":"SECRET"}\n\n',
    'event: policy_proposal\ndata: {"text":"Regula"}\n\n',
    `event: done\ndata: {"decision_ids":["${ID1}"]}\n\n`,
    'event: delta\ndata: {"text":"după"}\n\n',
  ]);
  assert.equal(gata, true);
  // Semnele de viață ale API-ului nu trec mai departe: ruta trimite ale ei.
  assert.equal(
    iesire,
    'event: delta\ndata: {"text":"Am mutat "}\n\n' +
      'event: policy_proposal\ndata: {"text":"Regula"}\n\n' +
      `event: done\ndata: {"decizii":["${ID1}"]}\n\n`,
  );
  assert.doesNotMatch(iesire, /SECRET|model/);
});

test("traducătorul: error închide fluxul, fără mesajul serverului", () => {
  const { iesire, gata } = traduce(['event: delta\ndata: {"text":"a"}\n\nevent: error\ndata: {"code":"x","message":"SECRET"}\n\n']);
  assert.equal(gata, true);
  assert.equal(iesire, 'event: delta\ndata: {"text":"a"}\n\nevent: error\ndata: {"cod":"eroare"}\n\n');
});

test("traducătorul: un flux terminat fără done, sau o tăcere prea lungă, devine eroare; după închidere nu mai iese nimic", () => {
  const { t } = traduce(['event: delta\ndata: {"text":"a"}\n\n']);
  assert.equal(t.sfarsit(), 'event: error\ndata: {"cod":"eroare"}\n\n');
  assert.equal(t.sfarsit(), "");
  assert.equal(t.inactiv(), "");
  const doi = traduce([]).t;
  assert.equal(doi.inactiv(), 'event: error\ndata: {"cod":"eroare"}\n\n');
  assert.deepEqual(doi.bucata(octeti('event: delta\ndata: {"text":"a"}\n\n')), { text: "", gata: true });
  const trei = traduce([`event: done\ndata: {"decision_ids":[]}\n\n`]).t;
  assert.equal(trei.sfarsit(), "", "după done, sfârșitul fluxului e firesc");
});

test("traducătorul: un done stricat închide cu eroare", () => {
  const { iesire, gata } = traduce(['event: done\ndata: {"decision_ids":7}\n\n']);
  assert.equal(gata, true);
  assert.equal(iesire, 'event: error\ndata: {"cod":"eroare"}\n\n');
});

test("traducătorul: peste 64 KiB de text în delta, eroare și închidere", () => {
  const bucata = "ă".repeat(1000); // 2000 de octeți
  const n = Math.floor(LIMITA_DELTA_OCTETI / 2000);
  const mesaje = Array.from({ length: n }, () => `event: delta\ndata: ${JSON.stringify({ text: bucata })}\n\n`);
  const sub = traduce(mesaje);
  assert.equal(sub.gata, false);
  const peste = traduce([...mesaje, `event: delta\ndata: ${JSON.stringify({ text: bucata })}\n\n`]);
  assert.equal(peste.gata, true);
  assert.ok(peste.iesire.endsWith('event: error\ndata: {"cod":"eroare"}\n\n'));
  assert.equal(peste.iesire.split("event: delta").length - 1, n, "delta de peste limită nu mai trece");
});

// --- În browser: fluxul panoului ---

test("textSse și dinPanou fac drumul întreg; în browser, doar câmpurile panoului", () => {
  const toate: MesajPanou[] = [
    { fel: "delta", text: "Bună „seara” ăîșț\nrând" },
    { fel: "propunere", text: "Regula" },
    { fel: "gata", decizii: [ID1] },
    { fel: "eroare", cod: "indisponibil" },
    { fel: "eroare", cod: "eroare" },
  ];
  const c = cititorSse();
  const citite = c.citeste(octeti(toate.map(textSse).join("") + VIATA)).flatMap((x) => (x.fel === "mesaj" ? [dinPanou(x)] : []));
  assert.deepEqual(citite, toate);
  assert.equal(dinPanou(m("delta", { text: 1 })), null);
  assert.equal(dinPanou(m("done", { decizii: ["x", ID2] })), null, "un id nevalid strică mesajul în browser");
  assert.equal(dinPanou(m("error", { cod: "altceva" })), null);
  assert.equal(dinPanou(m("policy_proposal", { text: "x".repeat(281) })), null);
  assert.equal(dinPanou(m("ciudat", { text: "x" })), null);
});

test("traducătorul: exact 64 KiB de text în delta trec, un octet în plus nu", () => {
  const mesaj = (text: string) => `event: delta\ndata: ${JSON.stringify({ text })}\n\n`;
  const plin = Array.from({ length: 64 }, () => mesaj("a".repeat(1024)));
  assert.equal(LIMITA_DELTA_OCTETI, 65_536);
  const exact = traduce(plin);
  assert.equal(exact.gata, false);
  assert.equal(exact.t.sfarsit(), 'event: error\ndata: {"cod":"eroare"}\n\n', "fără done, doar sfârșitul e eroare");
  const unulPeste = traduce([...plin, mesaj("b")]);
  assert.equal(unulPeste.gata, true);
  assert.ok(unulPeste.iesire.endsWith('event: error\ndata: {"cod":"eroare"}\n\n'));
  assert.doesNotMatch(unulPeste.iesire, /"b"/);
});

test("traducătorul: după done nu mai iese nimic, nici din aceeași bucată, nici din una următoare", () => {
  const done = `event: done\ndata: {"decision_ids":[]}\n\n`;
  const dupa = 'event: delta\ndata: {"text":"după"}\n\n: ping\n\nevent: error\ndata: {"code":"x"}\n\n';
  const aceeasi = traduce([`event: delta\ndata: {"text":"a"}\n\n${done}${dupa}`]);
  assert.equal(aceeasi.gata, true);
  assert.equal(aceeasi.iesire, 'event: delta\ndata: {"text":"a"}\n\nevent: done\ndata: {"decizii":[]}\n\n');
  const urmatoare = traduce([done, dupa]);
  assert.equal(urmatoare.iesire, 'event: done\ndata: {"decizii":[]}\n\n');
  assert.deepEqual(urmatoare.t.bucata(octeti(dupa)), { text: "", gata: true });
  assert.equal(urmatoare.t.sfarsit(), "");
});

test("cititorul: o linie fără sfârșit peste 128 KiB se oprește o singură dată, cu memoria și timpul mărginite", () => {
  assert.equal(LIMITA_LINIE_OCTETI, 128 * 1024);
  const t = traducator();
  const bucata = octeti("data: ".padEnd(16 * 1024, "x"));
  let iesire = "";
  let gataLa = -1;
  const inceput = performance.now();
  for (let i = 0; i < 64; i++) {
    const r = t.bucata(bucata);
    iesire += r.text;
    if (r.gata && gataLa < 0) gataLa = i;
  }
  iesire += t.sfarsit();
  const ms = performance.now() - inceput;
  assert.equal(gataLa, 8, "128 KiB = 8 bucăți de 16 KiB; a noua trece de limită");
  assert.equal(iesire, 'event: error\ndata: {"cod":"eroare"}\n\n', "o singură eroare");
  assert.ok(ms < 500, `${ms} ms`);
});

test("cititorul: liniile scurte în bucăți multe nu ating limita; un mesaj din multe linii `data:` peste 128 KiB se oprește", () => {
  const c = cititorSse();
  const mesaje = [];
  for (let i = 0; i < 300; i++) mesaje.push(...c.citeste(octeti(`event: delta\ndata: {"text":"${"y".repeat(1000)}"}\n\n`)));
  assert.equal(mesaje.length, 300);
  assert.ok(mesaje.every((m) => m.fel === "mesaj"));
  const d = cititorSse();
  const multe = [];
  for (let i = 0; i < 200; i++) multe.push(...d.citeste(octeti(`data: ${"z".repeat(1000)}\n`)));
  assert.deepEqual(multe, [{ fel: "prea_lung" }]);
  assert.deepEqual(d.citeste(octeti("\n")), []);
});

test("cititorul: căutarea sfârșitului de linie privește doar bucata nouă (CR la capăt, LF în bucata următoare)", () => {
  const c = cititorSse();
  const r = [...c.citeste(octeti("event: delta\r")), ...c.citeste(octeti("\ndata: {\"text\":\"a\"}\r")), ...c.citeste(octeti("\n\r\n"))];
  assert.deepEqual(r, [{ fel: "mesaj", nume: "delta", date: '{"text":"a"}' }]);
});

test("traducătorul: cel mult o propunere de regulă pe răspuns, prima; celelalte nu ies", () => {
  const p = (t: string) => `event: policy_proposal\ndata: ${JSON.stringify({ text: t })}\n\n`;
  const { iesire } = traduce([p("Prima") + p("A doua"), p("A treia"), 'event: done\ndata: {"decision_ids":[]}\n\n']);
  assert.equal(iesire, 'event: policy_proposal\ndata: {"text":"Prima"}\n\nevent: done\ndata: {"decizii":[]}\n\n');
  // O propunere stricată nu ocupă locul primei bune.
  const { iesire: doi } = traduce([p("x".repeat(281)) + p("Bună") + p("Încă una")]);
  assert.equal(doi, 'event: policy_proposal\ndata: {"text":"Bună"}\n\n');
});

test("cititorul: liniile `data:` goale numără și ele (octeții + 1 fiecare); 60 000 de linii goale se opresc o dată", () => {
  const c = cititorSse();
  const iesire = [];
  const bucata = octeti("data:\n".repeat(10_000));
  for (let i = 0; i < 6; i++) iesire.push(...c.citeste(bucata));
  assert.deepEqual(iesire, [{ fel: "prea_lung" }]);
});

test("cititorul: un mesaj are cel mult 1 024 de linii `data:`; 1 024 trec, 1 025 nu", () => {
  const mesaj = (n: number) => octeti(`event: delta\n${"data: a\n".repeat(n)}\n`);
  const bun = cititorSse().citeste(mesaj(1024));
  assert.equal(bun.length, 1);
  assert.equal(bun[0].fel, "mesaj");
  assert.deepEqual(cititorSse().citeste(mesaj(1025)), [{ fel: "prea_lung" }]);
});

test("cititorul: un flux lung și sănătos (multe linii, tăiate între bucăți) nu atinge niciodată limita", () => {
  const c = cititorSse();
  const un = `event: delta\ndata: ${JSON.stringify({ text: "y".repeat(180) })}\n\n: ping\n\n`;
  const tot = octeti(un.repeat(5000)); // ~1 MB, peste orice limită dacă s-ar aduna
  let mesaje = 0;
  for (let de = 0; de < tot.length; de += 777)
    for (const m of c.citeste(tot.slice(de, de + 777))) {
      assert.notEqual(m.fel, "prea_lung");
      if (m.fel === "mesaj") mesaje++;
    }
  assert.equal(mesaje, 5000);
});

test("traducătorul: un milion de linii de comentariu nu ies spre browser una câte una", () => {
  const t = traducator();
  const bucata = octeti(":\n".repeat(50_000));
  let iesire = "";
  for (let i = 0; i < 20; i++) iesire += t.bucata(bucata).text;
  assert.equal(iesire, "");
});

test("traducătorul: un mesaj din 1 025 de linii `data:` închide fluxul cu o singură eroare", () => {
  const t = traducator();
  const r = t.bucata(octeti(`event: delta\n${"data: a\n".repeat(1025)}\n`));
  assert.deepEqual(r, { text: 'event: error\ndata: {"cod":"eroare"}\n\n', gata: true });
});

const PROPUNERI_GOALE = ["  \u200b\u200b\u2060\ufeff  ", "\u200b\u200c\u200d"];

test("policy_proposal doar din spații sau lățime zero nu iese; textul care iese e cel curățat", () => {
  const p = (t: string) => `event: policy_proposal\ndata: ${JSON.stringify({ text: t })}\n\n`;
  for (const gol of PROPUNERI_GOALE) {
    assert.equal(dinApi(m("policy_proposal", { text: gol })), null);
    assert.equal(dinPanou(m("policy_proposal", { text: gol })), null);
  }
  // O propunere goală nu e „prima”: cea bună de după ea iese.
  const { iesire } = traduce([p(PROPUNERI_GOALE[0]) + p(PROPUNERI_GOALE[1]), p(" \u200bBună\ufeff "), p("A doua")]);
  assert.equal(iesire, 'event: policy_proposal\ndata: {"text":"Bună"}\n\n');
});

test("cititorul: exact 128 KiB într-un mesaj trec, un octet în plus nu", () => {
  // O linie `data:` numără octeții ei plus 1.
  const mesaj = (n: number) => octeti(`data: ${"a".repeat(n - 1)}\n\n`);
  const bun = cititorSse().citeste(mesaj(LIMITA_LINIE_OCTETI));
  assert.equal(bun.length, 1);
  assert.equal(bun[0].fel, "mesaj");
  assert.deepEqual(cititorSse().citeste(mesaj(LIMITA_LINIE_OCTETI + 1)), [{ fel: "prea_lung" }]);
});

test("E1: o propunere doar din caractere de format nu iese; U+202E dintr-o propunere dispare", () => {
  for (const gol of ["‎‏", "‮", "⁦⁩", "­", "\u{E0041}", "ㅤ", "⠀", "️", "͏", "\ud800"]) {
    assert.equal(dinApi(m("policy_proposal", { text: gol })), null, gol.codePointAt(0)!.toString(16));
    assert.equal(dinPanou(m("policy_proposal", { text: gol })), null, gol.codePointAt(0)!.toString(16));
  }
  assert.deepEqual(dinApi(m("policy_proposal", { text: "Nu închide ‮Acces rapid Vest" })), { fel: "propunere", text: "Nu închide Acces rapid Vest" });
});
