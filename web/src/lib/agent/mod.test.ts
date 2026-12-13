import assert from "node:assert/strict";
import { test } from "node:test";
import { TABLOU_PROBA } from "./date-test.ts";
import {
  TEXT_FARA_PIN,
  CONFIRMARE_AUTONOM,
  type Comutator,
  type RandRegula,
  cereConfirmare,
  comutator,
  explicatie,
  linieMod,
  modAfisat,
  pas,
  pasRegula,
  RAND_LINISTIT,
  REGULI,
  textStare,
  textSursaRegula,
} from "./mod.ts";

// --- Textele: modul ales și starea agentului ---

test("starea activă și cea oprită au câte o etichetă scurtă", () => {
  assert.equal(textStare({ fel: "activ" }), "Agentul lucrează");
  assert.equal(textStare({ fel: "oprit" }), "Agent oprit");
});

test("pauza spune de la ce oră, de ce și că dispecerul lucrează mai departe", () => {
  assert.equal(
    textStare({ fel: "pauza", motiv: "api", text: "API-ul Claude nu răspunde", din: "21:32" }),
    "Agent în pauză de la 21:32: API-ul Claude nu răspunde. Dispecerul lucrează mai departe.",
  );
  // Un motiv care se încheie deja cu punct nu primește încă unul.
  assert.equal(
    textStare({ fel: "pauza", motiv: "om", text: "Oprit pentru verificare.", din: "22:05" }),
    "Agent în pauză de la 22:05: Oprit pentru verificare. Dispecerul lucrează mai departe.",
  );
});

test("un agent neconfigurat pe server este indisponibil, cu motivul lui", () => {
  assert.equal(textStare({ fel: "indisponibil", text: "lipsește cheia API" }), "Agent indisponibil: lipsește cheia API");
});

test("fiecare mod are propoziția care spune ce înseamnă", () => {
  assert.equal(explicatie("oprit"), "Agentul nu hotărăște nimic. Dispecerul lucrează singur.");
  assert.equal(explicatie("supravegheat"), "Fiecare acțiune așteaptă acceptul tău.");
  assert.equal(
    explicatie("autonom"),
    "Mutările interne se aplică singure. Ce ajunge la vizitatori și închiderile așteaptă acceptul tău.",
  );
  assert.equal(CONFIRMARE_AUTONOM, "Agentul va aplica singur mutările interne. Treci pe Autonom?");
});

test("doar trecerea pe Autonom dintr-alt mod cere confirmare", () => {
  assert.equal(cereConfirmare("oprit", "autonom"), true);
  assert.equal(cereConfirmare("supravegheat", "autonom"), true);
  assert.equal(cereConfirmare("autonom", "autonom"), false);
  assert.equal(cereConfirmare("autonom", "oprit"), false);
  assert.equal(cereConfirmare("autonom", "supravegheat"), false);
  assert.equal(cereConfirmare("oprit", "supravegheat"), false);
  assert.equal(cereConfirmare("supravegheat", "oprit"), false);
});

// --- Comutatorul modului ---

test("cât schimbarea e în zbor, rândul spune spre ce mod se trece; altfel explică modul confirmat", () => {
  assert.equal(linieMod(comutator("autonom")), explicatie("autonom"));
  assert.equal(linieMod({ ...comutator("autonom"), inZbor: "oprit" }), "Se trece la Oprit…");
  assert.equal(linieMod({ ...comutator("oprit"), inZbor: "supravegheat" }), "Se trece la Supravegheat…");
  assert.equal(linieMod({ ...comutator("oprit"), inZbor: "autonom" }), "Se trece la Autonom…");
  // Cât întreabă de Autonom, modul nu s-a schimbat: explicația rămâne a modului de acum.
  assert.equal(linieMod({ ...comutator("oprit"), deConfirmat: "autonom" }), explicatie("oprit"));
});

const linistit = (ales: Comutator["ales"] = "supravegheat"): Comutator => comutator(ales);

test("un comutator nou are doar modul ales", () => {
  assert.deepEqual(comutator("autonom"), { ales: "autonom", inZbor: null, deConfirmat: null, eroare: null });
});

test("alegerea modului deja ales nu schimbă nimic", () => {
  const s = linistit("supravegheat");
  assert.equal(pas(s, { fel: "cere", mod: "supravegheat" }), s);
});

test("trecerea pe Oprit pleacă direct, fără confirmare", () => {
  const s = pas(linistit("autonom"), { fel: "cere", mod: "oprit" });
  assert.deepEqual(s, { ales: "autonom", inZbor: "oprit", deConfirmat: null, eroare: null });
  assert.equal(modAfisat(s), "oprit", "cât cererea e în zbor, ținta se arată aleasă");
});

test("trecerea pe Supravegheat pleacă direct, fără confirmare", () => {
  const s = pas(linistit("autonom"), { fel: "cere", mod: "supravegheat" });
  assert.equal(s.inZbor, "supravegheat");
  assert.equal(s.deConfirmat, null);
});

test("trecerea pe Autonom întreabă întâi și nu trimite nimic", () => {
  const s = pas(linistit("supravegheat"), { fel: "cere", mod: "autonom" });
  assert.deepEqual(s, { ales: "supravegheat", inZbor: null, deConfirmat: "autonom", eroare: null });
  assert.equal(modAfisat(s), "supravegheat", "până la confirmare, modul rămâne cel vechi");
});

test("confirmarea trimite modul care aștepta", () => {
  const s = pas(pas(linistit("oprit"), { fel: "cere", mod: "autonom" }), { fel: "confirma" });
  assert.deepEqual(s, { ales: "oprit", inZbor: "autonom", deConfirmat: null, eroare: null });
});

test("renunțarea lasă modul neschimbat", () => {
  const s = pas(pas(linistit("supravegheat"), { fel: "cere", mod: "autonom" }), { fel: "renunta" });
  assert.deepEqual(s, linistit("supravegheat"));
});

test("confirmarea sau renunțarea fără nimic de confirmat nu schimbă nimic", () => {
  const s = linistit();
  assert.equal(pas(s, { fel: "confirma" }), s);
  assert.equal(pas(s, { fel: "renunta" }), s);
});

test("a doua cerere pentru Autonom, cât întrebarea e deschisă, nu schimbă nimic", () => {
  const s = pas(linistit(), { fel: "cere", mod: "autonom" });
  assert.equal(pas(s, { fel: "cere", mod: "autonom" }), s);
});

test("cât întreabă de Autonom, un clic pe Oprit închide întrebarea și pleacă direct", () => {
  const s = pas(pas(linistit("supravegheat"), { fel: "cere", mod: "autonom" }), { fel: "cere", mod: "oprit" });
  assert.deepEqual(s, { ales: "supravegheat", inZbor: "oprit", deConfirmat: null, eroare: null });
});

test("o cerere cât alta e în zbor nu schimbă nimic", () => {
  const s = pas(linistit("autonom"), { fel: "cere", mod: "oprit" });
  assert.equal(pas(s, { fel: "cere", mod: "supravegheat" }), s);
  assert.equal(pas(s, { fel: "cere", mod: "autonom" }), s);
  assert.equal(pas(s, { fel: "cere", mod: "oprit" }), s);
  assert.equal(pas(s, { fel: "confirma" }), s);
});

test("reușita face din țintă modul ales", () => {
  const s = pas(pas(linistit("autonom"), { fel: "cere", mod: "oprit" }), { fel: "reusit" });
  assert.deepEqual(s, linistit("oprit"));
});

test("eșecul întoarce la modul de dinainte, cu mesajul", () => {
  const s = pas(pas(linistit("autonom"), { fel: "cere", mod: "oprit" }), { fel: "esuat", mesaj: "Serverul nu răspunde." });
  assert.deepEqual(s, { ales: "autonom", inZbor: null, deConfirmat: null, eroare: "Serverul nu răspunde." });
  assert.equal(modAfisat(s), "autonom");
});

test("o cerere nouă șterge eroarea de dinainte", () => {
  const cuEroare: Comutator = { ...linistit("autonom"), eroare: "Serverul nu răspunde." };
  assert.equal(pas(cuEroare, { fel: "cere", mod: "oprit" }).eroare, null);
  assert.equal(pas(cuEroare, { fel: "cere", mod: "autonom" }), cuEroare, "modul deja ales rămâne fără efect");
});

test("un răspuns fără cerere în zbor nu schimbă nimic", () => {
  const s = linistit();
  assert.equal(pas(s, { fel: "reusit" }), s);
  assert.equal(pas(s, { fel: "esuat", mesaj: "x" }), s);
});

test("la un agent indisponibil, nicio cerere nu are efect", () => {
  const s = linistit("oprit");
  assert.equal(pas(s, { fel: "cere", mod: "supravegheat" }, { indisponibil: true }), s);
  assert.equal(pas(s, { fel: "cere", mod: "autonom" }, { indisponibil: true }), s);
  assert.equal(pas(s, { fel: "cere", mod: "oprit" }, { indisponibil: true }), s);
});

test("modul din date ține comutatorul la zi, dar nu întrerupe o cerere în zbor", () => {
  const s = linistit("autonom");
  assert.equal(pas(s, { fel: "din_date", mod: "autonom" }), s);
  assert.deepEqual(pas(s, { fel: "din_date", mod: "oprit" }), linistit("oprit"));
  const intrebare = pas(s, { fel: "cere", mod: "oprit" });
  assert.equal(pas(intrebare, { fel: "din_date", mod: "oprit" }), intrebare);
  // Modul s-a schimbat altundeva în Autonom: întrebarea despre Autonom nu mai are rost.
  const deConfirmat = pas(linistit("supravegheat"), { fel: "cere", mod: "autonom" });
  assert.deepEqual(pas(deConfirmat, { fel: "din_date", mod: "autonom" }), linistit("autonom"));
});

// --- Regulile permanente ---

test("regulile permanente: titlul, rândul de sub el, întrebarea și lista goală", () => {
  assert.deepEqual(REGULI, {
    titlu: "Reguli permanente",
    descriere: "Agentul le respectă la fiecare decizie. Le adaugi din chat.",
    intrebare: "Ștergi regula?",
    gol: "Nicio regulă permanentă.",
  });
});

const rand = (r: Partial<RandRegula> = {}): RandRegula => ({ ...RAND_LINISTIT, ...r });

test("ștergerea unei reguli întreabă întâi, pe rând", () => {
  assert.deepEqual(pasRegula(RAND_LINISTIT, { fel: "cere" }), rand({ faza: "intreaba" }));
});

test("renunțarea închide întrebarea și lasă regula", () => {
  assert.deepEqual(pasRegula(rand({ faza: "intreaba" }), { fel: "renunta" }), RAND_LINISTIT);
});

test("confirmarea pune rândul în zbor; încă un clic nu schimbă nimic", () => {
  const z = pasRegula(rand({ faza: "intreaba" }), { fel: "confirma" });
  assert.deepEqual(z, rand({ faza: "in_zbor" }));
  assert.equal(pasRegula(z, { fel: "confirma" }), z);
  assert.equal(pasRegula(z, { fel: "cere" }), z);
  assert.equal(pasRegula(z, { fel: "renunta" }), z);
});

test("eșecul ștergerii lasă regula, cu mesajul pe rând", () => {
  const r = pasRegula(rand({ faza: "in_zbor" }), { fel: "esuat", mesaj: "Regula nu mai există." });
  assert.deepEqual(r, rand({ eroare: "Regula nu mai există." }));
  // O nouă încercare șterge mesajul vechi.
  assert.deepEqual(pasRegula(r, { fel: "cere" }), rand({ faza: "intreaba" }));
});

test("evenimentele care nu se potrivesc fazei nu schimbă nimic", () => {
  assert.equal(pasRegula(RAND_LINISTIT, { fel: "confirma" }), RAND_LINISTIT);
  assert.equal(pasRegula(RAND_LINISTIT, { fel: "renunta" }), RAND_LINISTIT);
  assert.equal(pasRegula(RAND_LINISTIT, { fel: "esuat", mesaj: "x" }), RAND_LINISTIT);
  const i = rand({ faza: "intreaba" });
  assert.equal(pasRegula(i, { fel: "cere" }), i);
});

test("a doua linie a unei reguli spune sursa, nu ora; o sursă necunoscută nu are a doua linie", () => {
  assert.equal(textSursaRegula("chat"), "Adăugată din chat");
  assert.equal(textSursaRegula("panou"), "Scrisă în panou");
  assert.equal(textSursaRegula(null), null);
  assert.deepEqual(TABLOU_PROBA.reguli.map((r) => textSursaRegula(r.sursa)), ["Scrisă în panou", "Adăugată din chat"]);
});

// --- Renunțarea la PIN: totul revine cum era, fără mesaj ---

test("renunțarea la PIN în timpul unei schimbări de mod: comutatorul revine la modul de dinainte, fără eroare", () => {
  const s = pas(pas(linistit("supravegheat"), { fel: "cere", mod: "oprit" }), { fel: "anulat" });
  assert.deepEqual(s, linistit("supravegheat"));
  const l = linistit("oprit");
  assert.equal(pas(l, { fel: "anulat" }), l, "fără cerere în zbor nu schimbă nimic");
});

test("renunțarea la PIN în timpul ștergerii unei reguli: regula rămâne, fără mesaj", () => {
  assert.deepEqual(pasRegula(rand({ faza: "in_zbor" }), { fel: "anulat" }), RAND_LINISTIT);
  assert.equal(pasRegula(RAND_LINISTIT, { fel: "anulat" }), RAND_LINISTIT);
});

test("nota pentru un panou fără PIN, exact", () => {
  assert.equal(TEXT_FARA_PIN, "Fără PIN: oricine are adresa panoului poate da comenzi agentului.");
});
