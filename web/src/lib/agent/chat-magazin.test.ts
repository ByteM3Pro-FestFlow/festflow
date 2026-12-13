import assert from "node:assert/strict";
import { test } from "node:test";
import type { MesajConversatie } from "./chat.ts";
import type { MesajPanou } from "./chat-flux.ts";
import { type IesireChat, type TransportChat, chatLenes, creeazaChat, transportChatBrowser } from "./chat-magazin.ts";
import type { Raspuns } from "./tipuri";

const gol = () => new Promise((r) => setImmediate(r));

/** O rețea de test: fiecare cerere așteaptă până o încheie testul. */
function retea() {
  const cereri: {
    mesaje: MesajConversatie[];
    semnal: AbortSignal;
    pe: (m: MesajPanou) => void;
    pin: (s: "cere" | "dat") => void;
    incheie: (r: IesireChat) => void;
    arunca: () => void;
  }[] = [];
  const transport: TransportChat = {
    trimite: (mesaje, semnal, pe, pin) =>
      new Promise((incheie, arunca) => {
        cereri.push({ mesaje, semnal, pe, pin, incheie, arunca: () => arunca(new Error("rețea")) });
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

test("PIN: fereastra deschisă ține schimbul fără „Agentul scrie…”; PIN-ul bun îl pornește, o singură cerere", async () => {
  const r = retea();
  const c = creeazaChat(r.transport, async () => ({ ok: true }));
  c.trimite("Unde lipsesc oameni?");
  r.cereri[0].pin("cere");
  assert.equal(c.stare().schimburi[0].stare, "pin");
  r.cereri[0].pin("dat");
  assert.equal(c.stare().schimburi[0].stare, "asteapta");
  r.cereri[0].pe({ fel: "delta", text: "La Vest." });
  r.cereri[0].pe({ fel: "gata", decizii: [] });
  r.cereri[0].incheie("gata");
  await gol();
  assert.equal(c.stare().schimburi[0].stare, "gata");
  assert.equal(r.cereri.length, 1);
});

test("PIN: renunțarea scoate întrebarea și o dă înapoi; conversația de dinainte rămâne; un 401 mai târziu cere iar PIN-ul", async () => {
  const r = retea();
  const c = creeazaChat(r.transport, async () => ({ ok: true }));
  c.trimite("Prima");
  r.cereri[0].pe({ fel: "delta", text: "Răspuns." });
  r.cereri[0].pe({ fel: "gata", decizii: [] });
  r.cereri[0].incheie("gata");
  await gol();
  c.trimite("A doua");
  r.cereri[1].pin("cere");
  r.cereri[1].incheie("anulat");
  await gol();
  assert.deepEqual(c.stare().schimburi.map((s) => s.intrebare), ["Prima"]);
  assert.equal(c.stare().inapoi?.text, "A doua");
  assert.equal(c.stare().inZbor, null);
  // PIN-ul ținut minte nu mai e bun la o întrebare următoare: fereastra se deschide iar, conversația rămâne.
  c.trimite("A treia");
  r.cereri[2].pin("cere");
  assert.deepEqual(c.stare().schimburi.map((s) => `${s.intrebare}:${s.stare}`), ["Prima:gata", "A treia:pin"]);
});

test("PIN la salvarea unei reguli: renunțarea o lasă propusă", async () => {
  const r = retea();
  const c = creeazaChat(r.transport, async () => ({ ok: false, mesaj: "", anulat: true }));
  c.trimite("regulă");
  r.cereri[0].pe({ fel: "propunere", text: "R" });
  r.cereri[0].pe({ fel: "gata", decizii: [] });
  const id = c.stare().schimburi[0].id;
  await c.salveazaRegula(id);
  assert.deepEqual(c.stare().schimburi[0].regula?.stare, { fel: "propusa" });
});

test("un răspuns de 4800 de caractere, apoi o întrebare: istoricul trimis are cel mult 4000, cu „…”", async () => {
  const r = retea();
  const c = creeazaChat(r.transport, async () => ({ ok: true }));
  c.trimite("Lung?");
  const lung = "cuvant ".repeat(686).slice(0, 4800);
  r.cereri[0].pe({ fel: "delta", text: lung });
  r.cereri[0].pe({ fel: "gata", decizii: [] });
  r.cereri[0].incheie("gata");
  await gol();
  assert.equal(c.stare().schimburi[0].raspuns.length, 4800);
  c.trimite("Și?");
  const agent = r.cereri[1].mesaje[1];
  assert.equal(agent.rol, "agent");
  assert.ok(agent.text.length <= 4000);
  assert.ok(agent.text.endsWith("…"));
});

test("eșecul rutei ajunge ca motiv al schimbului", async () => {
  const r = retea();
  const c = creeazaChat(r.transport, async () => ({ ok: true }));
  c.trimite("a");
  r.cereri[0].incheie({ neajuns: "Serverul nu are încă chatul agentului." });
  await gol();
  assert.equal(c.stare().schimburi[0].stare, "esuat");
  assert.equal(c.stare().schimburi[0].motiv, "Serverul nu are încă chatul agentului.");
});

test("chatul leneș: „Oprește”, „Conversație nouă” și regulile nu creează nimic; pagina părăsită fără nimic în zbor nu anunță", async () => {
  let create = 0;
  const l = chatLenes(() => {
    create++;
    return creeazaChat(retea().transport, async () => ({ ok: true }));
  });
  l.opreste();
  l.noua();
  l.renuntaRegula(1);
  await l.salveazaRegula(1);
  assert.equal(create, 0);
  const r = retea();
  const c = creeazaChat(r.transport, async () => ({ ok: true }));
  let anunturi = 0;
  c.abonare(() => anunturi++);
  c.paraseste();
  assert.equal(anunturi, 0);
  assert.equal(c.stare(), c.stare());
  c.trimite("a");
  r.cereri[0].pe({ fel: "gata", decizii: [] });
  r.cereri[0].incheie("gata");
  await gol();
  const inainte = anunturi;
  c.paraseste();
  assert.equal(anunturi, inainte + 1, "conversația se uită și se anunță");
  assert.deepEqual(c.stare().schimburi, []);
});

// --- Transportul din browser, cu un `fetch` de test ---

const sse = (nume: string, date: unknown) => `event: ${nume}\ndata: ${JSON.stringify(date)}\n\n`;

/** Un corp de flux din bucăți; `anulat` spune dacă cititorul l-a închis. */
function flux(bucati: string[], { deschis = false } = {}) {
  const stare = { anulat: false };
  const codor = new TextEncoder();
  const body = new ReadableStream<Uint8Array>({
    start(c) {
      for (const b of bucati) c.enqueue(codor.encode(b));
      if (!deschis) c.close();
    },
    cancel() {
      stare.anulat = true;
    },
  });
  return { body, stare };
}

async function cuFetch(raspuns: () => Promise<Response>, f: (cereri: RequestInit[]) => Promise<void>) {
  const vechi = globalThis.fetch;
  const cereri: RequestInit[] = [];
  globalThis.fetch = (async (_url: unknown, init: RequestInit) => {
    cereri.push(init);
    return raspuns();
  }) as typeof fetch;
  try {
    await f(cereri);
  } finally {
    globalThis.fetch = vechi;
  }
}

const fara = () => {};
const FLUX = { "Content-Type": "text/event-stream; charset=utf-8" };

test("transportul din browser: 503 cu codul rutei `indisponibil` → indisponibil", async () => {
  const { body } = flux(['{"ok":false,"cod":"indisponibil","text":"Agentul nu este disponibil acum, deci nu poate răspunde."}']);
  await cuFetch(async () => new Response(body, { status: 503 }), async (cereri) => {
    const iesire = await transportChatBrowser.trimite([{ rol: "om", text: "a" }], new AbortController().signal, fara, fara);
    assert.equal(iesire, "indisponibil");
    assert.equal(cereri.length, 1);
    assert.equal(new Headers(cereri[0].headers).get("x-control-pin"), "");
    assert.deepEqual(JSON.parse(String(cereri[0].body)), { mesaje: [{ rol: "om", text: "a" }] });
  });
});

test("transportul din browser: mesajele ajung în ordine; după done fluxul se închide; fără done e rupt", async () => {
  const bun = flux([sse("delta", { text: "La " }), sse("delta", { text: "Vest." }) + sse("done", { decizii: [] }), sse("delta", { text: "după" })], { deschis: true });
  await cuFetch(async () => new Response(bun.body, { status: 200, headers: FLUX }), async () => {
    const primite: MesajPanou[] = [];
    const iesire = await transportChatBrowser.trimite([{ rol: "om", text: "a" }], new AbortController().signal, (m) => primite.push(m), fara);
    assert.equal(iesire, "gata");
    assert.deepEqual(primite, [{ fel: "delta", text: "La " }, { fel: "delta", text: "Vest." }, { fel: "gata", decizii: [] }]);
    assert.equal(bun.stare.anulat, true, "cititorul închide fluxul după done");
  });
  const rupt = flux([sse("delta", { text: "La " })]);
  await cuFetch(async () => new Response(rupt.body, { status: 200, headers: FLUX }), async () => {
    assert.equal(await transportChatBrowser.trimite([{ rol: "om", text: "a" }], new AbortController().signal, fara, fara), "rupt");
  });
});

test("transportul din browser: o eroare a rutei întoarce textul ei; altceva decât JSON sau rețeaua căzută, „Serverul nu răspunde”", async () => {
  const t = (status: number, corp: string) => async () => new Response(corp, { status, headers: { "Content-Type": "application/json" } });
  await cuFetch(t(404, JSON.stringify({ ok: false, cod: "negasit", text: "Serverul nu are încă chatul agentului." })), async () => {
    assert.deepEqual(await transportChatBrowser.trimite([], new AbortController().signal, fara, fara), { neajuns: "Serverul nu are încă chatul agentului." });
  });
  await cuFetch(t(502, "<html>Bad gateway</html>"), async () => {
    assert.deepEqual(await transportChatBrowser.trimite([], new AbortController().signal, fara, fara), { neajuns: "Serverul nu răspunde. Întrebarea nu a ajuns la agent." });
  });
  await cuFetch(
    async () => {
      throw new TypeError("Failed to fetch");
    },
    async () => {
      assert.deepEqual(await transportChatBrowser.trimite([], new AbortController().signal, fara, fara), { neajuns: "Serverul nu răspunde. Întrebarea nu a ajuns la agent." });
    },
  );
});

test("transportul din browser: un flux de panou cu o linie prea lungă se oprește ca rupt", async () => {
  const lung = flux([`data: ${"x".repeat(200 * 1024)}`], { deschis: true });
  await cuFetch(async () => new Response(lung.body, { status: 200, headers: FLUX }), async () => {
    assert.equal(await transportChatBrowser.trimite([], new AbortController().signal, fara, fara), "rupt");
    assert.equal(lung.stare.anulat, true);
  });
});

const html = (status: number) => async () => new Response("<html>Cloudflare</html>", { status, headers: { "Content-Type": "text/html" } });
const NU_RASPUNDE = { neajuns: "Serverul nu răspunde. Întrebarea nu a ajuns la agent." };

test("transportul din browser: o pagină HTML (tunelul) cu 503 sau cu 200 nu e „agentul indisponibil” și nici un răspuns", async () => {
  await cuFetch(html(503), async () => {
    assert.deepEqual(await transportChatBrowser.trimite([], new AbortController().signal, fara, fara), NU_RASPUNDE);
  });
  await cuFetch(html(200), async () => {
    assert.deepEqual(await transportChatBrowser.trimite([], new AbortController().signal, fara, fara), NU_RASPUNDE);
  });
  await cuFetch(async () => new Response(JSON.stringify({ ok: false, cod: "server", text: "x" }), { status: 503 }), async () => {
    assert.deepEqual(await transportChatBrowser.trimite([], new AbortController().signal, fara, fara), { neajuns: "x" });
  });
});

test("transportul din browser: textul rutei se arată doar dacă are 1..300 de caractere", async () => {
  const cu = (text: string) => async () => new Response(JSON.stringify({ ok: false, cod: "negasit", text }), { status: 404 });
  for (const [text, astept] of [
    ["", NU_RASPUNDE],
    ["x".repeat(301), NU_RASPUNDE],
    ["x".repeat(300), { neajuns: "x".repeat(300) }],
    ["Sunt prea multe conversații deschise acum. Încearcă din nou peste puțin.", { neajuns: "Sunt prea multe conversații deschise acum. Încearcă din nou peste puțin." }],
  ] as const)
    await cuFetch(cu(text), async () => {
      assert.deepEqual(await transportChatBrowser.trimite([], new AbortController().signal, fara, fara), astept, text.slice(0, 20));
    });
});

test("transportul din browser: fereastra PIN-ului cere, PIN-ul bun pleacă o dată; „Renunță” (null) e „anulat”, nu o eroare", async () => {
  const { inregistreazaIntrebarea } = await import("./pin.ts");
  const raspunsuri: (string | null)[] = [];
  let deschisa = 0;
  const scoate = inregistreazaIntrebarea({
    cere: async () => {
      deschisa++;
      return raspunsuri.shift() ?? null;
    },
    gata: () => {},
  });
  const pin401 = () => new Response(JSON.stringify({ ok: false, cod: "pin", text: "PIN greșit." }), { status: 401 });
  try {
    // PIN-ul bun: schimbul trece prin „cere” (fereastra deschisă, fără „Agentul scrie…”), apoi „dat”.
    raspunsuri.push("4321");
    let n = 0;
    const stari: string[] = [];
    await cuFetch(
      async () => (n++ === 0 ? pin401() : new Response(sse("done", { decizii: [] }), { status: 200, headers: FLUX })),
      async (cereri) => {
        const iesire = await transportChatBrowser.trimite([], new AbortController().signal, fara, (s) => stari.push(s));
        assert.equal(iesire, "gata");
        assert.deepEqual(stari, ["cere", "dat"]);
        assert.equal(cereri.length, 2);
        assert.equal(new Headers(cereri[1].headers).get("x-control-pin"), "4321");
      },
    );
    // Renunțarea: nicio cerere în plus, „anulat”.
    await cuFetch(async () => pin401(), async (cereri) => {
      const stari2: string[] = [];
      assert.equal(await transportChatBrowser.trimite([], new AbortController().signal, fara, (s) => stari2.push(s)), "anulat");
      assert.deepEqual(stari2, ["cere"]);
      assert.equal(cereri.length, 1);
    });
    assert.equal(deschisa, 2);
  } finally {
    scoate();
  }
});

test("magazinul: cât fereastra PIN-ului e deschisă schimbul nu „așteaptă”; renunțarea îl dă înapoi, fără eroare", async () => {
  const r = retea();
  const c = creeazaChat(r.transport, async () => ({ ok: true }));
  c.trimite("Întrebarea mea");
  r.cereri[0].pin("cere");
  assert.notEqual(c.stare().schimburi[0].stare, "asteapta");
  r.cereri[0].incheie("anulat");
  await gol();
  assert.deepEqual(c.stare().schimburi, []);
  assert.deepEqual(c.stare().inapoi, { text: "Întrebarea mea", nr: 1 });
});

test("transportul din browser: o salvare de regulă și o întrebare care așteaptă PIN-ul pleacă amândouă cu un singur PIN, o dată", async () => {
  const { CHEIE_PIN, cuPin, inregistreazaIntrebarea } = await import("./pin.ts");
  // Un test de mai sus a ținut minte PIN-ul (Node are `sessionStorage`): aici nu e niciunul.
  globalThis.sessionStorage?.removeItem(CHEIE_PIN);
  let ceriri = 0;
  let deschide: (pin: string) => void = () => {};
  const scoate = inregistreazaIntrebarea({
    cere: () => {
      ceriri++;
      return new Promise((g) => (deschide = g));
    },
    gata: () => {},
  });
  const trimise: string[] = [];
  const vechi = globalThis.fetch;
  globalThis.fetch = (async (url: string, init: RequestInit) => {
    const pin = new Headers(init.headers).get("x-control-pin");
    if (pin !== "4321") return new Response(JSON.stringify({ ok: false, cod: "pin", text: "PIN greșit." }), { status: 401 });
    trimise.push(String(url));
    return url.endsWith("/chat")
      ? new Response(sse("done", { decizii: [] }), { status: 200, headers: FLUX })
      : new Response(JSON.stringify({ ok: true }), { status: 201 });
  }) as typeof fetch;
  try {
    const regula = cuPin((pin) => fetch("/api/server/agent/reguli", { method: "POST", headers: { "X-Control-Pin": pin } }));
    await gol();
    const intrebare = transportChatBrowser.trimite([{ rol: "om", text: "a" }], new AbortController().signal, fara, fara);
    for (let i = 0; i < 5; i++) await gol();
    deschide("4321");
    assert.equal((await regula)?.status, 201);
    assert.equal(await intrebare, "gata");
    assert.equal(ceriri, 1, "o singură fereastră pentru amândouă");
    assert.deepEqual(trimise, ["/api/server/agent/reguli", "/api/server/agent/chat"]);
  } finally {
    globalThis.fetch = vechi;
    scoate();
  }
});

test("transportul din browser: un corp JSON fără `ok: false` nu e o eroare a rutei, deci textul lui nu se arată", async () => {
  for (const corp of [{ ok: true, cod: "x", text: "Nu se arată." }, { cod: "x", text: "Nu se arată." }])
    await cuFetch(async () => new Response(JSON.stringify(corp), { status: 502 }), async () => {
      assert.deepEqual(await transportChatBrowser.trimite([], new AbortController().signal, fara, fara), NU_RASPUNDE, JSON.stringify(corp));
    });
});
