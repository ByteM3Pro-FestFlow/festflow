import assert from "node:assert/strict";
import { test } from "node:test";
import type { MesajConversatie } from "./chat.ts";
import type { MesajPanou } from "./chat-flux.ts";
import { type TransportChat, chatLenes, creeazaChat } from "./chat-magazin.ts";
import type { Raspuns } from "./tipuri";

const gol = () => new Promise((r) => setImmediate(r));

/** O rețea de test: fiecare cerere așteaptă până o încheie testul. */
function retea() {
  const cereri: { mesaje: MesajConversatie[]; semnal: AbortSignal; pe: (m: MesajPanou) => void; incheie: (r: "gata" | "indisponibil" | "rupt") => void; arunca: () => void }[] = [];
  const transport: TransportChat = {
    trimite: (mesaje, semnal, pe) =>
      new Promise((incheie, arunca) => {
        cereri.push({ mesaje, semnal, pe, incheie, arunca: () => arunca(new Error("rețea")) });
        semnal.addEventListener("abort", () => arunca(new DOMException("oprit", "AbortError")));
      }),
  };
  return { cereri, transport };
}

test("o întrebare pleacă o dată, cu istoricul; răspunsul o pune la zi; ascultătorii află", async () => {
  const r = retea();
  const c = creeazaChat(r.transport, async () => ({ ok: true }));
  let anunturi = 0;
  c.abonare(() => anunturi++);
  assert.equal(c.trimite("  Unde lipsesc oameni? "), true);
  assert.equal(c.trimite("a doua"), false, "cât un răspuns e în zbor, nu pleacă altul");
  assert.equal(r.cereri.length, 1);
  assert.deepEqual(r.cereri[0].mesaje, [{ rol: "om", text: "Unde lipsesc oameni?" }]);
  r.cereri[0].pe({ fel: "delta", text: "La Vest." });
  r.cereri[0].pe({ fel: "gata", decizii: [] });
  r.cereri[0].incheie("gata");
  await gol();
  assert.equal(c.stare().schimburi[0].stare, "gata");
  assert.ok(anunturi >= 3);
  c.trimite("Și la Est?");
  assert.deepEqual(r.cereri[1].mesaje.map((m) => m.rol), ["om", "agent", "om"]);
});

test("„Oprește” oprește cererea și păstrează textul; un mesaj întârziat nu mai schimbă nimic", async () => {
  const r = retea();
  const c = creeazaChat(r.transport, async () => ({ ok: true }));
  c.trimite("a");
  r.cereri[0].pe({ fel: "delta", text: "par" });
  c.opreste();
  assert.equal(r.cereri[0].semnal.aborted, true);
  await gol();
  r.cereri[0].pe({ fel: "delta", text: "țial" });
  assert.equal(c.stare().schimburi[0].stare, "oprit");
  assert.equal(c.stare().schimburi[0].raspuns, "par");
});

test("503 devine „indisponibil”; rețeaua căzută sau un flux rupt, „esuat”; „Încearcă din nou” trimite iar aceeași întrebare", async () => {
  const r = retea();
  const c = creeazaChat(r.transport, async () => ({ ok: true }));
  c.trimite("a");
  r.cereri[0].incheie("indisponibil");
  await gol();
  assert.equal(c.stare().schimburi[0].stare, "indisponibil");
  assert.equal(c.reincearca(), true);
  assert.equal(r.cereri.length, 2);
  assert.deepEqual(r.cereri[1].mesaje, [{ rol: "om", text: "a" }]);
  r.cereri[1].arunca();
  await gol();
  assert.equal(c.stare().schimburi[0].stare, "esuat");
  c.reincearca();
  r.cereri[2].pe({ fel: "delta", text: "x" });
  r.cereri[2].incheie("rupt");
  await gol();
  assert.equal(c.stare().schimburi[0].stare, "esuat");
  assert.equal(c.stare().schimburi.length, 1);
});

test("conversație nouă oprește ce e în zbor și golește lista", async () => {
  const r = retea();
  const c = creeazaChat(r.transport, async () => ({ ok: true }));
  c.trimite("a");
  c.noua();
  assert.equal(r.cereri[0].semnal.aborted, true);
  assert.deepEqual(c.stare().schimburi, []);
  await gol();
  assert.deepEqual(c.stare().schimburi, []);
});

test("regula propusă se salvează doar la clic, o singură dată; eroarea rutei rămâne lângă ea", async () => {
  const r = retea();
  const salvate: string[] = [];
  let raspuns: Raspuns = { ok: false, mesaj: "Sunt deja 20 de reguli. Șterge una ca să o poți salva pe aceasta." };
  const c = creeazaChat(r.transport, async (text) => {
    salvate.push(text);
    return raspuns;
  });
  c.trimite("Nu lăsa medicul singur");
  r.cereri[0].pe({ fel: "propunere", text: "Punctul medical rămâne cu cel puțin doi oameni." });
  r.cereri[0].pe({ fel: "delta", text: "Propun o regulă." });
  r.cereri[0].pe({ fel: "gata", decizii: [] });
  const id = c.stare().schimburi[0].id;
  assert.deepEqual(salvate, []);
  const p = c.salveazaRegula(id);
  void c.salveazaRegula(id);
  assert.deepEqual(c.stare().schimburi[0].regula?.stare, { fel: "se_salveaza" });
  await p;
  assert.deepEqual(salvate, ["Punctul medical rămâne cu cel puțin doi oameni."]);
  assert.deepEqual(c.stare().schimburi[0].regula?.stare, { fel: "eroare", text: raspuns.ok ? "" : raspuns.mesaj });
  raspuns = { ok: true };
  await c.salveazaRegula(id);
  assert.deepEqual(c.stare().schimburi[0].regula?.stare, { fel: "salvata" });
  assert.equal(salvate.length, 2);
});

test("pagina părăsită oprește ce e în zbor și uită conversația", () => {
  const r = retea();
  const c = creeazaChat(r.transport, async () => ({ ok: true }));
  c.trimite("a");
  c.paraseste();
  assert.equal(r.cereri[0].semnal.aborted, true);
  assert.deepEqual(c.stare().schimburi, []);
});

test("chatul leneș nu creează nimic până la prima folosire", () => {
  let create = 0;
  const r = retea();
  const l = chatLenes(() => {
    create++;
    return creeazaChat(r.transport, async () => ({ ok: true }));
  });
  assert.deepEqual(l.stare().schimburi, []);
  l.paraseste();
  assert.equal(create, 0);
  l.trimite("a");
  assert.equal(create, 1);
  assert.equal(r.cereri.length, 1);
});
