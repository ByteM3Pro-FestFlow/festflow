import assert from "node:assert/strict";
import http from "node:http";
import type { AddressInfo } from "node:net";
import { test } from "node:test";
import { type CereApi, LIMITE_CHAT, creeazaRutaChat } from "./chat-ruta.ts";

const MESAJE = [{ role: "user" as const, text: "Unde lipsesc oameni?" }];
const codor = new TextEncoder();
const sse = (nume: string, date: unknown) => `event: ${nume}\ndata: ${JSON.stringify(date)}\n\n`;
const gol = () => new Promise((r) => setImmediate(r));
const asteapta = (ms: number) => new Promise((r) => setTimeout(r, ms));

/** Un API de test: fiecare cerere primește un flux pe care testul îl conduce. */
function api() {
  const cereri: { corp: string; semnal: AbortSignal; scrie: (t: string) => void; inchide: () => void; anulat: () => boolean; optiuni: unknown }[] = [];
  const cere: CereApi = async (_cale, semnal, corp, _metoda, optiuni) => {
    let c!: ReadableStreamDefaultController<Uint8Array>;
    let anulat = false;
    const body = new ReadableStream<Uint8Array>({
      start: (x) => void (c = x),
      cancel: () => void (anulat = true),
    });
    cereri.push({
      corp: corp ?? "",
      semnal,
      optiuni,
      scrie: (t) => c.enqueue(codor.encode(t)),
      inchide: () => c.close(),
      anulat: () => anulat,
    });
    return new Response(body, { status: 200, headers: { "Content-Type": "text/event-stream" } });
  };
  return { cereri, cere };
}

async function citesteTot(r: Response) {
  return r.text();
}

test("un răspuns obișnuit trece, iar fluxul închis eliberează locul", async () => {
  const a = api();
  const ruta = creeazaRutaChat({ cale: "/chat", cereApi: a.cere });
  const r = await ruta.raspunde(MESAJE, new AbortController().signal);
  assert.equal(r.status, 200);
  assert.equal(ruta.deschise(), 1);
  assert.deepEqual(a.cereri[0].optiuni, { redirect: "error" }, "o redirecționare nu e urmată");
  a.cereri[0].scrie(sse("delta", { text: "La Vest." }) + sse("done", { decision_ids: [] }));
  const text = await citesteTot(r);
  assert.equal(text, `${sse("delta", { text: "La Vest." })}${sse("done", { decizii: [] })}`);
  assert.equal(ruta.deschise(), 0);
});

test("o redirecționare a API-ului nu duce conversația în altă parte: „Serverul nu răspunde”", async () => {
  let alta = 0;
  const b = http.createServer((_q, s) => {
    alta++;
    s.writeHead(200, { "Content-Type": "text/event-stream" });
    s.end(sse("delta", { text: "DE LA ALTCINEVA" }) + sse("done", { decision_ids: [] }));
  });
  await new Promise<void>((g) => b.listen(0, "127.0.0.1", g));
  const portB = (b.address() as AddressInfo).port;
  const a = http.createServer((_q, s) => {
    s.writeHead(307, { Location: `http://127.0.0.1:${portB}/fura` });
    s.end();
  });
  await new Promise<void>((g) => a.listen(0, "127.0.0.1", g));
  const portA = (a.address() as AddressInfo).port;
  try {
    const cereApi: CereApi = (cale, semnal, corp, metoda, optiuni) =>
      fetch(`http://127.0.0.1:${portA}${cale}`, { method: metoda, body: corp, signal: semnal, ...(optiuni?.redirect && { redirect: optiuni.redirect }) });
    const ruta = creeazaRutaChat({ cale: "/chat", cereApi });
    const r = await ruta.raspunde(MESAJE, new AbortController().signal);
    assert.equal(r.status, 502);
    assert.deepEqual(await r.json(), { ok: false, cod: "retea", text: "Serverul nu răspunde. Întrebarea nu a ajuns la agent." });
    assert.equal(alta, 0, "a doua origine nu primește nimic");
    assert.equal(ruta.deschise(), 0);
  } finally {
    a.close();
    b.close();
  }
});

test("un flux durează cel mult DURATA_MS, cu semne de viață sau fără: apoi eroare, închidere, apelul oprit", async () => {
  const a = api();
  const ruta = creeazaRutaChat({ cale: "/chat", cereApi: a.cere, limite: { ...LIMITE_CHAT, DURATA_MS: 120, VIATA_MS: 20 } });
  const r = await ruta.raspunde(MESAJE, new AbortController().signal);
  const ping = setInterval(() => a.cereri[0].scrie(": ping\n\n"), 10);
  const t0 = Date.now();
  const text = await citesteTot(r);
  clearInterval(ping);
  const ms = Date.now() - t0;
  assert.ok(ms >= 110 && ms < 1000, `${ms} ms`);
  assert.ok(text.endsWith(sse("error", { cod: "eroare" })), text.slice(-60));
  assert.equal(a.cereri[0].semnal.aborted, true);
  assert.equal(ruta.deschise(), 0);
  assert.equal(LIMITE_CHAT.DURATA_MS, 180_000);
});

test("cel mult FLUXURI deschise: următorul primește 429 „ocupat” fără apel spre API; locurile se eliberează pe orice cale", async () => {
  const a = api();
  const ruta = creeazaRutaChat({ cale: "/chat", cereApi: a.cere });
  assert.equal(LIMITE_CHAT.FLUXURI, 8);
  // 50 de fluxuri deschise și încheiate în toate felurile: browserul pleacă, cititorul anulează, done, error, sfârșit.
  for (let i = 0; i < 50; i++) {
    const oprire = new AbortController();
    const r = await ruta.raspunde(MESAJE, oprire.signal);
    const c = a.cereri.at(-1)!;
    switch (i % 5) {
      case 0:
        oprire.abort();
        break;
      case 1:
        await r.body!.cancel();
        break;
      case 2:
        c.scrie(sse("done", { decision_ids: [] }));
        break;
      case 3:
        c.scrie(sse("error", { code: "x" }));
        break;
      case 4:
        c.inchide();
        break;
    }
    if (i % 5 >= 2) await citesteTot(r);
    await gol();
  }
  await asteapta(20);
  assert.equal(ruta.deschise(), 0, "niciun loc pierdut");
  const deschise = [];
  for (let i = 0; i < 8; i++) deschise.push(await ruta.raspunde(MESAJE, new AbortController().signal));
  assert.ok(deschise.every((r) => r.status === 200));
  const inainte = a.cereri.length;
  const noua = await ruta.raspunde(MESAJE, new AbortController().signal);
  assert.equal(noua.status, 429);
  assert.deepEqual(await noua.json(), { ok: false, cod: "ocupat", text: "Sunt prea multe conversații deschise acum. Încearcă din nou peste puțin." });
  assert.equal(a.cereri.length, inainte, "a noua nu ajunge la API");
  for (const r of deschise) await r.body!.cancel();
  await gol();
  assert.equal(ruta.deschise(), 0);
});

test("un API care nu răspunde la antete sau răspunde cu eroare eliberează locul", async () => {
  const ruta = creeazaRutaChat({
    cale: "/chat",
    cereApi: async (_c, semnal) =>
      new Promise((_g, rau) => semnal.addEventListener("abort", () => rau(new DOMException("timp", "TimeoutError")))),
    limite: { ...LIMITE_CHAT, ANTET_MS: 30 },
  });
  const r = await ruta.raspunde(MESAJE, new AbortController().signal);
  assert.equal(r.status, 504);
  assert.equal(ruta.deschise(), 0);
  const doi = creeazaRutaChat({ cale: "/chat", cereApi: async () => new Response("SECRET", { status: 500 }) });
  const r2 = await doi.raspunde(MESAJE, new AbortController().signal);
  assert.equal(r2.status, 502);
  assert.doesNotMatch(await r2.text(), /SECRET/);
  assert.equal(doi.deschise(), 0);
  const trei = creeazaRutaChat({ cale: "/chat", cereApi: async () => new Response("{}", { status: 503 }) });
  assert.equal((await trei.raspunde(MESAJE, new AbortController().signal)).status, 503);
  assert.equal(trei.deschise(), 0);
});

test("un browser care nu citește: ruta nu mai citește din API cât coada e plină, deci memoria rămâne mărginită", async () => {
  let citite = 0;
  let anulat = false;
  // Fiecare bucată a API-ului dă ~1 KiB spre browser; limita de 64 KiB a textului nu se atinge în test.
  const bucata = codor.encode(sse("delta", { text: "x".repeat(1000) }));
  const limite = { ...LIMITE_CHAT, COADA_OCTETI: 8 * 1024 };
  const ruta = creeazaRutaChat({
    cale: "/chat",
    limite,
    cereApi: async () =>
      new Response(
        new ReadableStream<Uint8Array>({
          async pull(c) {
            await asteapta(1);
            citite++;
            c.enqueue(bucata);
          },
          cancel() {
            anulat = true;
          },
        }),
        { status: 200 },
      ),
  });
  const r = await ruta.raspunde(MESAJE, new AbortController().signal);
  await asteapta(100);
  const dupaUnTimp = citite;
  await asteapta(100);
  assert.equal(citite, dupaUnTimp, "nu se mai citește nimic cât browserul nu citește");
  assert.ok(citite <= 6, `${citite} bucăți citite (pragul de citire e 2 KiB)`);
  assert.equal(ruta.deschise(), 1);
  // Browserul începe să citească: fluxul merge mai departe.
  const cititor = r.body!.getReader();
  for (let i = 0; i < 10; i++) await cititor.read();
  assert.ok(citite > dupaUnTimp);
  await cititor.cancel();
  await gol();
  assert.equal(anulat, true);
  assert.equal(ruta.deschise(), 0);
});

test("coada spre browser nu trece de COADA_OCTETI: o bucată a API-ului care ar depăși-o oprește fluxul cu eroare", async () => {
  const a = api();
  const ruta = creeazaRutaChat({ cale: "/chat", cereApi: a.cere, limite: { ...LIMITE_CHAT, COADA_OCTETI: 256 } });
  const r = await ruta.raspunde(MESAJE, new AbortController().signal);
  a.cereri[0].scrie(sse("delta", { text: "x".repeat(100) }).repeat(5));
  await asteapta(30);
  assert.equal(ruta.deschise(), 0);
  assert.equal(a.cereri[0].semnal.aborted, true);
  const text = await citesteTot(r);
  assert.ok(text.endsWith(sse("error", { cod: "eroare" })), text.slice(-50));
});

test("semnele de viață ale rutei: doar când coada e goală, deci nu se adună la un browser care nu citește", async () => {
  const a = api();
  const ruta = creeazaRutaChat({ cale: "/chat", cereApi: a.cere, limite: { ...LIMITE_CHAT, VIATA_MS: 2 } });
  const r = await ruta.raspunde(MESAJE, new AbortController().signal);
  await asteapta(100);
  // Fără citire: cel mult un semn de viață stă în coadă.
  assert.equal(ruta.deschise(), 1);
  const cititor = r.body!.getReader();
  let inCoada = 0;
  for (;;) {
    const x = await Promise.race([cititor.read(), asteapta(1).then(() => null)]);
    if (!x || x.done) break;
    inCoada += x.value.length;
  }
  assert.ok(inCoada <= 8, `${inCoada} octeți în coadă`);
  await cititor.cancel();
});

test("un milion de linii de comentariu de la API: câteva semne de viață spre browser, memoria nu crește", async () => {
  const a = api();
  // Semnele de viață ale rutei rar (60 s): fluxul trebuie să meargă singur, fără ele, până la `done`.
  const ruta = creeazaRutaChat({ cale: "/chat", cereApi: a.cere, limite: { ...LIMITE_CHAT, VIATA_MS: 60_000 } });
  const r = await ruta.raspunde(MESAJE, new AbortController().signal);
  const inainte = process.memoryUsage().heapUsed;
  const t0 = Date.now();
  const bucata = ":\n".repeat(50_000);
  for (let i = 0; i < 20; i++) a.cereri[0].scrie(bucata);
  a.cereri[0].scrie(sse("done", { decision_ids: [] }));
  const text = await citesteTot(r);
  const secunde = (Date.now() - t0) / 1000;
  const viata = text.split(": \n\n").length - 1;
  assert.ok(viata <= Math.ceil(secunde) + 1, `${viata} semne de viață în ${secunde} s`);
  assert.ok(secunde < 3, `${secunde} s: citirea nu trebuie să aștepte semnele de viață`);
  assert.ok(text.endsWith(sse("done", { decizii: [] })));
  assert.ok(text.length < 200, `${text.length} octeți spre browser`);
  assert.ok(process.memoryUsage().heapUsed - inainte < 32 * 1024 * 1024);
});
