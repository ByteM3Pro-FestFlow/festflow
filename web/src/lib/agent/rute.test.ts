import assert from "node:assert/strict";
import { test } from "node:test";
import { LIMITA_CORP_CHAT, TEXTE, chatDinCorp, eroare, eroareChat, idValid, modDinCorp, regulaDinCorp, revizieDinCerere, textRegulaCurat, textAgentLipsa, textParte } from "./rute.ts";

test("doar un UUID trece drept id; nimic care poate schimba calea spre server", () => {
  assert.ok(idValid("6b1f0c52-7d3e-4a2b-9c41-0e5f8a7d2b90"));
  assert.ok(idValid("6B1F0C52-7D3E-4A2B-9C41-0E5F8A7D2B90"), "contractul compară fără majuscule");
  for (const id of ["", "../mode", "a/b", "%2e%2e%2fmode", "..", ".", "x".repeat(300), "6b1f0c52-7d3e-4a2b-9c41-0e5f8a7d2b90/../../mode", "6b1f0c52-7d3e-4a2b-9c41-0e5f8a7d2b9", " 6b1f0c52-7d3e-4a2b-9c41-0e5f8a7d2b90", "6b1f0c52-7d3e-4a2b-9c41-0e5f8a7d2b90\n", null, 5])
    assert.equal(idValid(id), false, String(id));
});

test("corpul schimbării modului: unul dintre cele trei cuvinte, nimic altceva", () => {
  assert.equal(modDinCorp('{"mod":"autonom"}'), "autonom");
  assert.equal(modDinCorp('{"mod":"oprit"}'), "oprit");
  for (const c of ['{"mod":"autonomous"}', '{"mode":"off"}', '{"mod":"oprit","x":1}', '["oprit"]', "oprit", "", "null", `{"mod":"${"a".repeat(300)}"}`])
    assert.equal(modDinCorp(c), null, c);
});

test("revizia de la care se cer schimbările: un întreg nenegativ", () => {
  assert.equal(revizieDinCerere("0"), 0);
  assert.equal(revizieDinCerere("42"), 42);
  for (const v of [null, "", "-1", "1.5", "abc", "1e3", "9".repeat(20)]) assert.equal(revizieDinCerere(v), null, String(v));
});

test("erorile serverului devin texte ale panoului, fără corpul răspunsului", () => {
  assert.deepEqual(eroare("accepta", { fel: "raspuns", status: 409 }), {
    status: 409,
    corp: { ok: false, cod: "nu_mai_merge", text: "Decizia nu mai așteaptă acceptul: a fost respinsă sau a expirat." },
  });
  assert.equal(eroare("anuleaza", { fel: "raspuns", status: 409 }).corp.text, "Decizia nu mai are nicio acțiune care se poate anula.");
  assert.equal(eroare("regula", { fel: "raspuns", status: 404 }).corp.text, "Regula nu mai există.");
  assert.equal(eroare("mod", { fel: "raspuns", status: 404 }).corp.text, "Serverul nu are agentul de operațiuni.");
  assert.deepEqual(eroare("respinge", { fel: "raspuns", status: 422 }).corp.cod, "invalid");
  // Un 401 sau 403 de la server nu ajunge ca atare în browser: este o problemă a serverului panoului.
  for (const status of [401, 403]) assert.deepEqual(eroare("accepta", { fel: "raspuns", status }), { status: 502, corp: { ok: false, cod: "acces", text: "Serverul a refuzat accesul panoului. Comanda nu s-a aplicat." } });
  assert.equal(eroare("accepta", { fel: "raspuns", status: 500 }).corp.cod, "server");
  assert.equal(eroare("accepta", { fel: "timp" }).status, 504);
  assert.equal(eroare("accepta", { fel: "retea" }).corp.cod, "retea");
  assert.equal(eroare("accepta", { fel: "forma" }).corp.cod, "forma");
});

test("de ce lipsește o parte și agentul pe care serverul nu îl are", () => {
  assert.equal(textParte({ fel: "raspuns", status: 404 }), "serverul nu are încă aceste date");
  assert.equal(textParte({ fel: "timp" }), "serverul nu a răspuns la timp");
  assert.equal(textAgentLipsa({ fel: "raspuns", status: 404 }), "serverul nu are încă agentul de operațiuni.");
  assert.equal(textAgentLipsa({ fel: "retea" }), "serverul nu răspunde.");
});

test("corpul chatului: 1..40 mesaje, fiecare exact `rol` și `text`, ultimul al omului; scris în cuvintele contractului", () => {
  const corp = (mesaje: unknown) => JSON.stringify({ mesaje });
  assert.deepEqual(chatDinCorp(corp([{ rol: "om", text: "De ce?" }])), [{ role: "user", text: "De ce?" }]);
  assert.deepEqual(
    chatDinCorp(corp([{ rol: "om", text: "a" }, { rol: "agent", text: "b" }, { rol: "om", text: "x".repeat(4000) }])),
    [{ role: "user", text: "a" }, { role: "assistant", text: "b" }, { role: "user", text: "x".repeat(4000) }],
  );
  const patruzeci = Array.from({ length: 40 }, (_, i) => ({ rol: i % 2 === 0 ? "agent" : "om", text: "t" }));
  assert.equal(chatDinCorp(corp(patruzeci))?.length, 40);
  const rele: [string, string][] = [
    ["nu e JSON", "{"],
    ["fără mesaje", "{}"],
    ["listă goală", corp([])],
    ["41 de mesaje", corp([...patruzeci, { rol: "om", text: "t" }])],
    ["ultimul al agentului", corp([{ rol: "om", text: "a" }, { rol: "agent", text: "b" }])],
    ["rol necunoscut", corp([{ rol: "user", text: "a" }])],
    ["text gol", corp([{ rol: "om", text: "" }])],
    ["text prea lung", corp([{ rol: "om", text: "x".repeat(4001) }])],
    ["text care nu e șir", corp([{ rol: "om", text: 5 }])],
    ["câmp în plus în mesaj", corp([{ rol: "om", text: "a", role: "user" }])],
    ["câmp lipsă", corp([{ rol: "om" }])],
    ["mesaj care nu e obiect", corp(["a"])],
    ["câmp în plus în corp", JSON.stringify({ mesaje: [{ rol: "om", text: "a" }], model: "x" })],
    ["listă în loc de obiect", JSON.stringify([{ rol: "om", text: "a" }])],
    ["prea mare", JSON.stringify({ mesaje: [{ rol: "om", text: "a" }], x: "y".repeat(LIMITA_CORP_CHAT) })],
  ];
  for (const [ce, c] of rele) assert.equal(chatDinCorp(c), null, ce);
});

test("corpul unei reguli noi: doar `text`, fără spațiile de la capete, 1..280 de caractere", () => {
  assert.equal(regulaDinCorp(JSON.stringify({ text: "  Nu lăsa medicul singur. " })), "Nu lăsa medicul singur.");
  assert.equal(regulaDinCorp(JSON.stringify({ text: "x".repeat(280) })), "x".repeat(280));
  for (const c of ["{", "{}", '{"text":""}', '{"text":"   "}', JSON.stringify({ text: "x".repeat(281) }), '{"text":5}', '{"text":"a","source":"human"}', '["a"]'])
    assert.equal(regulaDinCorp(c), null, c.slice(0, 30));
});

test("chatul și regula nouă au textele lor pentru 404 și 409", () => {
  assert.equal(eroare("regula_noua", { fel: "raspuns", status: 409 }).corp.cod, "limita_reguli");
  assert.equal(eroare("regula_noua", { fel: "raspuns", status: 409 }).corp.text, "Sunt deja 20 de reguli. Șterge una ca să o poți salva pe aceasta.");
  assert.equal(eroareChat({ fel: "raspuns", status: 404 }).corp.cod, "negasit");
  assert.equal(TEXTE.indisponibil, "Agentul nu este disponibil acum, deci nu poate răspunde.");
});

// Paza scrierilor: originea și secțiunea întâi, apoi PIN-ul operatorului, apoi mărimea corpului, abia apoi citirea.
test("paza unei scrieri: originea, secțiunea pornită, PIN-ul, apoi mărimea corpului", async () => {
  const { verificaScriere } = await import("./rute.ts");
  const bun = { altaParte: false, cuJson: true, contentType: "application/json", pornit: true, pinBun: true };
  assert.equal(verificaScriere(bun), null);
  assert.deepEqual(verificaScriere({ ...bun, altaParte: true, pinBun: false }), { status: 403, cod: "origine" });
  assert.deepEqual(verificaScriere({ ...bun, contentType: "text/plain" }), { status: 403, cod: "origine" });
  assert.equal(verificaScriere({ ...bun, cuJson: false, contentType: null }), null, "ștergerea unei reguli nu are corp");
  assert.deepEqual(verificaScriere({ ...bun, pornit: false, pinBun: false }), { status: 404, cod: "oprit" });
  assert.deepEqual(verificaScriere({ ...bun, pinBun: false }), { status: 401, cod: "pin" });
  assert.equal(TEXTE.pin, "PIN greșit.");
  // Mărimea: `Content-Length` lipsă, care nu e număr sau peste limită → 413, înainte de citire.
  const cu = (lungime: string | null) => verificaScriere({ ...bun, lungime: { valoare: lungime, max: 200 } });
  assert.equal(cu("17"), null);
  assert.equal(cu("200"), null);
  for (const l of [null, "", "abc", "201", "10485760", "-1", "1e3", "17, 17"]) assert.deepEqual(cu(l), { status: 413, cod: "prea_mare" }, String(l));
  // PIN-ul vine înaintea mărimii: fără PIN, nici nu se spune cât de mare poate fi corpul.
  assert.deepEqual(verificaScriere({ ...bun, pinBun: false, lungime: { valoare: "10485760", max: 200 } }), { status: 401, cod: "pin" });
});

test("chat: limita corpului lasă orice conversație permisă de contract (1 MiB), verificată din Content-Length", async () => {
  const { verificaScriere } = await import("./rute.ts");
  assert.equal(LIMITA_CORP_CHAT, 1024 * 1024);
  const octeti = (s: string) => new TextEncoder().encode(s).length;
  const doi = JSON.stringify({ mesaje: Array.from({ length: 39 }, (_, i) => ({ rol: i % 2 ? "agent" : "om", text: "ă".repeat(4000) })) });
  const sase = JSON.stringify({ mesaje: Array.from({ length: 40 }, (_, i) => ({ rol: i % 2 ? "om" : "agent", text: "\u0001".repeat(4000) })) });
  const bun = { altaParte: false, cuJson: true, contentType: "application/json", pornit: true, pinBun: true };
  for (const corp of [doi, sase]) {
    assert.ok(octeti(corp) <= LIMITA_CORP_CHAT, String(octeti(corp)));
    assert.equal(verificaScriere({ ...bun, lungime: { valoare: String(octeti(corp)), max: LIMITA_CORP_CHAT } }), null);
    assert.notEqual(chatDinCorp(corp), null);
  }
  const peste = { valoare: String(LIMITA_CORP_CHAT + 1), max: LIMITA_CORP_CHAT };
  assert.deepEqual(verificaScriere({ ...bun, lungime: peste }), { status: 413, cod: "prea_mare" });
  // Ordinea: PIN-ul (401) înaintea mărimii (413), fără PIN sau cu unul greșit; nimic nu se citește și nu pleacă spre API.
  assert.deepEqual(verificaScriere({ ...bun, pinBun: false, lungime: peste }), { status: 401, cod: "pin" });
  assert.deepEqual(verificaScriere({ ...bun, pinBun: false, lungime: { valoare: "20", max: LIMITA_CORP_CHAT } }), { status: 401, cod: "pin" });
  assert.deepEqual(verificaScriere({ ...bun, pornit: false, pinBun: false, lungime: peste }), { status: 404, cod: "oprit" });
});

test("chat: un răspuns peste 4000 de caractere rămâne refuzat de rută", () => {
  assert.equal(chatDinCorp(JSON.stringify({ mesaje: [{ rol: "om", text: "a" }, { rol: "agent", text: "x".repeat(4001) }, { rol: "om", text: "b" }] })), null);
});

test("chat: textele unei cereri care nu a ajuns la agent sunt ale chatului, nu ale comenzilor", () => {
  const nuRaspunde = "Serverul nu răspunde. Întrebarea nu a ajuns la agent.";
  assert.deepEqual(eroareChat({ fel: "raspuns", status: 404 }), { status: 404, corp: { ok: false, cod: "negasit", text: "Serverul nu are încă chatul agentului." } });
  for (const s of [401, 403])
    assert.deepEqual(eroareChat({ fel: "raspuns", status: s }), {
      status: 502,
      corp: { ok: false, cod: "acces", text: "Serverul a refuzat accesul panoului. Întrebarea nu a ajuns la agent." },
    });
  assert.deepEqual(eroareChat({ fel: "retea" }).corp.text, nuRaspunde);
  assert.deepEqual(eroareChat({ fel: "timp" }), { status: 504, corp: { ok: false, cod: "timp", text: nuRaspunde } });
  for (const s of [500, 502, 504, 418]) assert.equal(eroareChat({ fel: "raspuns", status: s }).corp.text, nuRaspunde);
  assert.equal(eroareChat({ fel: "forma" }).corp.text, nuRaspunde);
  for (const i of [{ fel: "retea" as const }, { fel: "raspuns" as const, status: 403 }]) assert.doesNotMatch(eroareChat(i).corp.text, /Comanda/);
});

test("regula nouă: doar spații, caractere de lățime zero sau de control se refuză; acestea se scot din text", () => {
  const c = (text: string) => regulaDinCorp(JSON.stringify({ text }));
  for (const gol of ["   ", "\u200b", "\u200b\u200c\u200d", "\u2060\ufeff", "\u0000\u0007\u001f", "\u007f\u0085\u009f", " \u200b \t\n \ufeff "])
    assert.equal(c(gol), null, JSON.stringify(gol));
  assert.equal(c(" \u200bNu lăsa\u0007 medicul\ufeff singur.\u200d "), "Nu lăsa medicul singur.");
  assert.equal(c(`${"x".repeat(280)}\u200b`), "x".repeat(280));
  assert.equal(c("x".repeat(281)), null);
});

test("chat: textul pentru prea multe conversații deschise", () => {
  assert.equal(TEXTE.ocupat, "Sunt prea multe conversații deschise acum. Încearcă din nou peste puțin.");
});

// Cele două texte ale verificatorului: doar spații și lățime zero, apoi doar lățime zero.
const PROPUNERI_GOALE = ["  \u200b\u200b\u2060\ufeff  ", "\u200b\u200c\u200d"];

test("textul folosibil al unei reguli: aceeași curățare ca la salvare, apoi 1..280 de caractere", () => {
  for (const gol of [...PROPUNERI_GOALE, "", "   ", "\u0000\u0007", 3, null, undefined]) assert.equal(textRegulaCurat(gol), null, JSON.stringify(gol));
  assert.equal(textRegulaCurat(" \u200bNu lăsa\u0007 medicul\ufeff singur.\u200d "), "Nu lăsa medicul singur.");
  assert.equal(textRegulaCurat(`\u200b${"x".repeat(280)}\u200b`), "x".repeat(280));
  assert.equal(textRegulaCurat("x".repeat(281)), null);
  for (const t of [" \u200bA\u0007 b ", "x".repeat(281), PROPUNERI_GOALE[0]]) assert.equal(regulaDinCorp(JSON.stringify({ text: t })), textRegulaCurat(t));
});

// --- E1: caracterele care nu se văd sau schimbă cum se arată textul ---

/** Codurile găsite de verificator: fiecare singur nu e o regulă. */
const INVIZIBILE_VERIFICATOR = [
  "‎‏",
  ...["‪", "‫", "‬", "‭", "‮", "⁦", "⁧", "⁨", "⁩"],
  ...["­", "⁡", "⁢", "⁣", "⁤", "᠎", "͏", "؜", "️", "ㅤ", "⠀", "\u{E0041}", "\ud800", "\udc00"],
  ...["ᅟ", "ᅠ"],
];

test("E1: fiecare caracter invizibil al verificatorului, singur, nu e o regulă (nici la salvare, nici ca propunere)", () => {
  for (const c of INVIZIBILE_VERIFICATOR) {
    const nume = [...c].map((x) => x.codePointAt(0)!.toString(16)).join(",");
    assert.equal(textRegulaCurat(c), null, nume);
    assert.equal(textRegulaCurat(` ${c} ${c}\t`), null, nume);
    assert.equal(regulaDinCorp(JSON.stringify({ text: c })), null, nume);
  }
});

test("E1: în mijlocul unei reguli, caracterele de format și de control dispar, iar restul rămâne întreg", () => {
  const PRE = "Nu închide ";
  const POST = "Acces rapid Vest";
  // Cc, Cf și Cs se scot de tot; spațiile „pline” (U+3164, U+2800, U+115F, U+1160) devin un spațiu.
  for (const c of ["‎", "‏", "‪", "‫", "‬", "‭", "‮", "⁦", "⁧", "⁨", "⁩", "­", "⁡", "⁤", "᠎", "؜", "\u{E0041}", "\ud800", "\udfff"])
    assert.equal(textRegulaCurat(`${PRE}${c}${POST}`), `${PRE}${POST}`, c.codePointAt(0)!.toString(16));
  for (const c of ["ㅤ", "⠀", "ᅟ", "ᅠ"]) assert.equal(textRegulaCurat(`${PRE}${c}${POST}`), `${PRE}${POST}`, c.codePointAt(0)!.toString(16));
  // Semnele care se combină cu litera dinainte (Mn) nu sunt de format: rămân, nu schimbă ordinea textului.
  for (const c of ["͏", "️"]) assert.equal(textRegulaCurat(`${PRE}${c}${POST}`), `${PRE}${c}${POST}`);
  assert.equal(textRegulaCurat("Nu închide ‮Acces rapid Vest"), "Nu închide Acces rapid Vest", "suprascrierea direcției a dispărut");
  assert.doesNotMatch(textRegulaCurat("‮abc‬ ⁧x⁩")!, /[‪-‮⁦-⁩]/);
});

test("E1: o regulă obișnuită, cu diacritice și punctuație, rămâne neschimbată; spațiile multiple devin unul", () => {
  const bun = "Punctul medical de la Nibiru Arena rămâne cu cel puțin doi oameni (după ora 22:00), „mereu”; fără excepții!";
  assert.equal(textRegulaCurat(bun), bun);
  assert.equal(regulaDinCorp(JSON.stringify({ text: bun })), bun);
  assert.equal(textRegulaCurat("  Șase   oameni\n\tla  Vest  "), "Șase oameni la Vest");
  assert.equal(textRegulaCurat("12"), "12", "o cifră ajunge");
  for (const fara of ["...", "—", "!!! ???", "⠀⠀", "( )"]) assert.equal(textRegulaCurat(fara), null, `${fara}: nicio literă sau cifră`);
  assert.equal(textRegulaCurat(`${"a".repeat(280)}‮   `), "a".repeat(280));
  assert.equal(textRegulaCurat(`${"a ".repeat(140)}b`), null, "281 de caractere după curățare");
});

// --- E4: o întrebare doar din spații ---

test("E4: o întrebare doar din spații se refuză; una bună pleacă așa cum a fost scrisă", () => {
  const corp = (text: string) => JSON.stringify({ mesaje: [{ rol: "om", text }] });
  for (const gol of [" ", "   \n\t  ", " 　"]) assert.equal(chatDinCorp(corp(gol)), null, JSON.stringify(gol));
  assert.deepEqual(chatDinCorp(corp("  Unde lipsesc oameni?\n")), [{ role: "user", text: "  Unde lipsesc oameni?\n" }]);
  assert.equal(chatDinCorp(corp(`x${" ".repeat(4000)}`)), null, "lungimea de 4000 se măsoară pe textul trimis");
});
