import assert from "node:assert/strict";
import { test } from "node:test";
import { LIMITA_CORP_CHAT, TEXTE, chatDinCorp, eroare, idValid, modDinCorp, regulaDinCorp, revizieDinCerere, textAgentLipsa, textParte } from "./rute.ts";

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
  assert.equal(eroare("chat", { fel: "raspuns", status: 404 }).corp.cod, "negasit");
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

