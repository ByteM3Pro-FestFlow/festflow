import assert from "node:assert/strict";
import { test } from "node:test";
import { eroare, idValid, modDinCorp, revizieDinCerere, textAgentLipsa, textParte } from "./rute.ts";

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
