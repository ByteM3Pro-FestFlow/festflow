import assert from "node:assert/strict";
import { test } from "node:test";
import { ANTET_PIN, CHEIE_PIN, type IntrebarePin, cuPin } from "./pin.ts";

// Un server de test cu PIN-ul 4321 și o fereastră de test care răspunde ce i se spune.
const PIN = "4321";
const raspuns401 = () => Response.json({ ok: false, cod: "pin", text: "PIN greșit." }, { status: 401 });

function stocare(initial?: string) {
  const m = new Map<string, string>(initial === undefined ? [] : [[CHEIE_PIN, initial]]);
  return { getItem: (k: string) => m.get(k) ?? null, setItem: (k: string, v: string) => void m.set(k, v), m };
}

function server() {
  const trimise: string[] = [];
  return {
    trimise,
    trimite: async (pin: string) => {
      trimise.push(pin);
      return pin === PIN ? Response.json({ ok: true }) : raspuns401();
    },
  };
}

function fereastra(raspunsuri: (string | null)[]) {
  const cerute: boolean[] = [];
  let inchisa = 0;
  const i: IntrebarePin = {
    async cere(gresit) {
      cerute.push(gresit);
      // Întrebată mai des decât a pregătit testul: eșuează imediat, ca o implementare greșită să nu blocheze suita.
      if (raspunsuri.length === 0) throw new Error("fereastra a fost întrebată de prea multe ori");
      return raspunsuri.shift()!;
    },
    gata: () => void inchisa++,
  };
  return { i, cerute, inchisa: () => inchisa };
}

test("numele antetului și cheia din sessionStorage, comune cu turul și camera de control", () => {
  assert.equal(ANTET_PIN, "X-Control-Pin");
  assert.equal(CHEIE_PIN, "festflow-pin");
});

test("cu PIN-ul bun ținut minte: o singură cerere, fără întrebare", async () => {
  const s = server();
  const f = fereastra([]);
  const r = await cuPin(s.trimite, { stocare: stocare(PIN), intrebare: f.i });
  assert.equal(r?.status, 200);
  assert.deepEqual(s.trimise, [PIN]);
  assert.deepEqual(f.cerute, []);
  assert.equal(f.inchisa(), 0);
});

test("fără PIN: întreabă, repetă comanda o dată cu PIN-ul dat și îl ține minte", async () => {
  const s = server();
  const st = stocare();
  const f = fereastra([PIN]);
  const r = await cuPin(s.trimite, { stocare: st, intrebare: f.i });
  assert.equal(r?.status, 200);
  assert.deepEqual(s.trimise, ["", PIN]);
  assert.deepEqual(f.cerute, [false], "prima întrebare nu spune „PIN greșit”");
  assert.equal(st.m.get(CHEIE_PIN), PIN);
  assert.equal(f.inchisa(), 1);
});

test("un PIN greșit: fereastra rămâne, spune „PIN greșit”, iar fiecare PIN dat repetă comanda o singură dată", async () => {
  const s = server();
  const f = fereastra(["1111", "2222", PIN]);
  const r = await cuPin(s.trimite, { stocare: stocare(), intrebare: f.i });
  assert.equal(r?.status, 200);
  assert.deepEqual(s.trimise, ["", "1111", "2222", PIN]);
  assert.deepEqual(f.cerute, [false, true, true]);
  assert.equal(f.inchisa(), 1);
});

test("un PIN vechi ținut minte și refuzat: întrebarea spune de la început că e greșit", async () => {
  const s = server();
  const f = fereastra([PIN]);
  await cuPin(s.trimite, { stocare: stocare("0000"), intrebare: f.i });
  assert.deepEqual(f.cerute, [true]);
});

test("„Renunță”: comanda nu mai pleacă, rezultatul este `null`, fereastra se închide", async () => {
  const s = server();
  const f = fereastra([null]);
  assert.equal(await cuPin(s.trimite, { stocare: stocare(), intrebare: f.i }), null);
  assert.deepEqual(s.trimise, [""]);
  assert.equal(f.inchisa(), 1);
});

test("un 401 care nu e despre PIN și orice alt răspuns trec neatinse; fără fereastră, 401 ajunge la cine a cerut", async () => {
  const f = fereastra([PIN]);
  const alt = await cuPin(async () => Response.json({ ok: false, cod: "acces" }, { status: 401 }), { stocare: stocare(), intrebare: f.i });
  assert.equal(alt?.status, 401);
  assert.deepEqual(f.cerute, []);
  const faraFereastra = await cuPin(server().trimite, { stocare: stocare(), intrebare: null });
  assert.equal(faraFereastra?.status, 401);
  assert.deepEqual(await faraFereastra?.json(), { ok: false, cod: "pin", text: "PIN greșit." }, "corpul se poate citi încă");
});

test("o eroare de rețea la repetare închide fereastra și ajunge la cine a cerut", async () => {
  const f = fereastra([PIN]);
  let n = 0;
  const trimite = async () => {
    if (n++ === 0) return raspuns401();
    throw new Error("rețea");
  };
  await assert.rejects(cuPin(trimite, { stocare: stocare(), intrebare: f.i }));
  assert.equal(f.inchisa(), 1);
});

// --- Mai multe comenzi care așteaptă PIN-ul: o singură fereastră pentru toate ---

/** Testele cu fereastra condusă de test au o limită de timp: o implementare greșită care întreabă din nou eșuează. */
const testScurt = (nume: string, f: () => Promise<void>) => test(nume, { timeout: 2000 }, f);

/** O fereastră la care testul răspunde când vrea. */
function fereastraManuala() {
  const cerute: boolean[] = [];
  let inchisa = 0;
  let raspunde: ((pin: string | null) => void) | null = null;
  const i: IntrebarePin = {
    cere(gresit) {
      cerute.push(gresit);
      return new Promise((g) => (raspunde = g));
    },
    gata: () => void inchisa++,
  };
  return {
    i,
    cerute,
    inchisa: () => inchisa,
    deschisa: () => raspunde !== null,
    raspunde(pin: string | null) {
      const f = raspunde!;
      raspunde = null;
      f(pin);
    },
  };
}

/** Un server comun: fiecare comandă își ține cererile; `ordine` arată în ce ordine au plecat, peste toate. */
function serverComun(pinuri: Record<string, string> = {}) {
  const ordine: string[] = [];
  const trimise: Record<string, string[]> = {};
  const comanda = (nume: string) => async (pin: string) => {
    ordine.push(`${nume}:${pin}`);
    (trimise[nume] ??= []).push(pin);
    return pin === (pinuri[nume] ?? PIN) ? Response.json({ ok: true, nume }) : raspuns401();
  };
  return { ordine, trimise, comanda };
}

const pasi = () => new Promise((r) => setTimeout(r, 0));

testScurt("două comenzi refuzate în același moment: o fereastră, iar PIN-ul dat le repetă pe amândouă, în ordinea în care au plecat", async () => {
  const s = serverComun();
  const f = fereastraManuala();
  const st = stocare("0000");
  const a = cuPin(s.comanda("mod"), { stocare: st, intrebare: f.i });
  const b = cuPin(s.comanda("accept"), { stocare: st, intrebare: f.i });
  await pasi();
  assert.deepEqual(f.cerute, [true], "o singură întrebare, care spune că PIN-ul ținut minte e greșit");
  f.raspunde(PIN);
  assert.deepEqual(await (await a)!.json(), { ok: true, nume: "mod" });
  assert.deepEqual(await (await b)!.json(), { ok: true, nume: "accept" });
  assert.deepEqual(s.ordine, ["mod:0000", "accept:0000", `mod:${PIN}`, `accept:${PIN}`]);
  assert.equal(f.inchisa(), 1);
  assert.equal(st.m.get(CHEIE_PIN), PIN);
});

testScurt("trei comenzi, una refuzată din nou: fereastra rămâne cu „PIN greșit”, iar doar aceea mai așteaptă", async () => {
  const s = serverComun({ regula: "9999" });
  const f = fereastraManuala();
  const st = stocare("0000");
  const rez: (string | null)[] = [];
  const porneste = (nume: string) => cuPin(s.comanda(nume), { stocare: st, intrebare: f.i }).then((r) => void rez.push(r ? `${nume}:${r.status}` : `${nume}:null`));
  const toate = Promise.all([porneste("mod"), porneste("accept"), porneste("regula")]);
  await pasi();
  f.raspunde(PIN);
  await pasi();
  await pasi();
  assert.deepEqual(rez, ["mod:200", "accept:200"]);
  assert.deepEqual(f.cerute, [true, true], "a doua întrebare spune „PIN greșit”");
  assert.equal(f.inchisa(), 0, "fereastra rămâne deschisă");
  f.raspunde("9999");
  await toate;
  assert.deepEqual(rez, ["mod:200", "accept:200", "regula:200"]);
  assert.deepEqual(s.trimise, { mod: ["0000", PIN], accept: ["0000", PIN], regula: ["0000", PIN, "9999"] }, "nicio comandă trecută nu pleacă din nou");
  assert.equal(f.inchisa(), 1);
});

testScurt("„Renunță” cu trei comenzi în așteptare: niciuna nu mai pleacă, toate primesc `null`, fereastra se închide o dată", async () => {
  const s = serverComun();
  const f = fereastraManuala();
  const st = stocare("0000");
  const toate = Promise.all(["mod", "accept", "regula"].map((n) => cuPin(s.comanda(n), { stocare: st, intrebare: f.i })));
  await pasi();
  f.raspunde(null);
  assert.deepEqual(await toate, [null, null, null]);
  assert.deepEqual(f.cerute, [true], "după „Renunță”, fereastra nu mai e întrebată");
  assert.deepEqual(s.trimise, { mod: ["0000"], accept: ["0000"], regula: ["0000"] });
  assert.equal(f.inchisa(), 1);
  assert.equal(st.m.get(CHEIE_PIN), "0000", "PIN-ul ținut minte nu se schimbă");
});

testScurt("ordinea e cea a comenzilor, nu a refuzurilor: o comandă mai veche al cărei 401 vine mai târziu pleacă tot prima", async () => {
  const s = serverComun();
  const f = fereastraManuala();
  const st = stocare("0000");
  let elibereaza!: () => void;
  const tarziu = new Promise<void>((r) => (elibereaza = r));
  let prima = true;
  const lent = async (pin: string) => {
    if (prima) {
      prima = false;
      await tarziu;
    }
    return s.comanda("vechi")(pin);
  };
  const a = cuPin(lent, { stocare: st, intrebare: f.i });
  const b = cuPin(s.comanda("nou"), { stocare: st, intrebare: f.i });
  await pasi();
  elibereaza();
  await pasi();
  f.raspunde(PIN);
  await Promise.all([a, b]);
  assert.deepEqual(s.ordine, ["nou:0000", "vechi:0000", `vechi:${PIN}`, `nou:${PIN}`]);
});

testScurt("o comandă nouă cât fereastra e deschisă intră în aceeași așteptare și pleacă o dată cu PIN-ul dat", async () => {
  const s = serverComun();
  const f = fereastraManuala();
  const st = stocare("0000");
  const a = cuPin(s.comanda("mod"), { stocare: st, intrebare: f.i });
  await pasi();
  const b = cuPin(s.comanda("accept"), { stocare: st, intrebare: f.i });
  await pasi();
  assert.deepEqual(f.cerute, [true]);
  f.raspunde(PIN);
  assert.equal((await a)?.status, 200);
  assert.equal((await b)?.status, 200);
  assert.deepEqual(s.trimise, { mod: ["0000", PIN], accept: ["0000", PIN] });
  assert.equal(f.inchisa(), 1);
});

// --- Runda 3: PIN-urile refuzate se țin minte toate; testele nu așteaptă la nesfârșit o promisiune ---

/** Urmărește o promisiune fără s-o aștepte: testul vede după câțiva pași dacă s-a încheiat și cu ce. */
function urmareste<T>(p: Promise<T>) {
  const s: { gata: boolean; valoare?: T; eroare?: unknown } = { gata: false };
  p.then(
    (v) => Object.assign(s, { gata: true, valoare: v }),
    (e) => Object.assign(s, { gata: true, eroare: e }),
  );
  return s;
}

testScurt("o comandă nu pleacă din nou cu niciun PIN cu care a fost refuzată: 0000 ținut minte, apoi zz1, zz1, 0000", async () => {
  const s = server();
  const f = fereastra(["zz1", "zz1", "0000", PIN]);
  const r = await cuPin(s.trimite, { stocare: stocare("0000"), intrebare: f.i });
  assert.equal(r?.status, 200);
  assert.deepEqual(s.trimise, ["0000", "zz1", PIN], "nici al doilea zz1, nici 0000 nu mai pleacă");
  assert.deepEqual(f.cerute, [true, true, true, true], "un PIN deja refuzat primește „PIN greșit” pe loc");
});

testScurt("același PIN greșit de două ori: nu pleacă a doua oară", async () => {
  const s = server();
  const f = fereastra(["1111", "1111", PIN]);
  await cuPin(s.trimite, { stocare: stocare(), intrebare: f.i });
  assert.deepEqual(s.trimise, ["", "1111", PIN]);
  assert.deepEqual(f.cerute, [false, true, true]);
});

testScurt("PIN-ul dat în fereastră e chiar cel ținut minte și refuzat: nu pleacă, fereastra spune „PIN greșit”", async () => {
  const s = server();
  const f = fereastra(["0000", PIN]);
  await cuPin(s.trimite, { stocare: stocare("0000"), intrebare: f.i });
  assert.deepEqual(s.trimise, ["0000", PIN]);
  assert.deepEqual(f.cerute, [true, true]);
});

testScurt("două comenzi refuzate cu PIN-uri diferite: un PIN pleacă doar spre cea care nu l-a încercat", async () => {
  const s = serverComun();
  const f = fereastraManuala();
  const a = urmareste(cuPin(s.comanda("mod"), { stocare: stocare("1111"), intrebare: f.i }));
  const b = urmareste(cuPin(s.comanda("accept"), { stocare: stocare("2222"), intrebare: f.i }));
  await pasi();
  f.raspunde("1111");
  await pasi();
  assert.deepEqual(s.ordine, ["mod:1111", "accept:2222", "accept:1111"]);
  f.raspunde(PIN);
  await pasi();
  await pasi();
  assert.ok(a.gata && b.gata);
  assert.deepEqual(s.ordine, ["mod:1111", "accept:2222", "accept:1111", `mod:${PIN}`, `accept:${PIN}`]);
});

testScurt("o comandă care intră cât celelalte se repetă își ia locul după ordinea în care a plecat", async () => {
  const s = serverComun();
  const f = fereastraManuala();
  const st = stocare("0000");
  let elibereazaA!: () => void;
  let elibereazaC!: () => void;
  const poartaA = new Promise<void>((r) => (elibereazaA = r));
  const poartaC = new Promise<void>((r) => (elibereazaC = r));
  // a: prima cerere imediat, repetarea așteaptă; c: plecată a doua, dar 401 îi vine abia cât se repetă a; b: imediat.
  const a = urmareste(cuPin(async (pin) => (pin === "0000" ? s.comanda("a")(pin) : poartaA.then(() => s.comanda("a")(pin))), { stocare: st, intrebare: f.i }));
  const c = urmareste(cuPin(async (pin) => (pin === "0000" ? poartaC.then(() => s.comanda("c")(pin)) : s.comanda("c")(pin)), { stocare: st, intrebare: f.i }));
  const b = urmareste(cuPin(s.comanda("b"), { stocare: st, intrebare: f.i }));
  await pasi();
  f.raspunde(PIN);
  await pasi();
  elibereazaC();
  await pasi();
  elibereazaA();
  await pasi();
  await pasi();
  assert.ok(a.gata && b.gata && c.gata);
  assert.deepEqual(s.ordine, ["a:0000", "b:0000", "c:0000", `a:${PIN}`, `c:${PIN}`, `b:${PIN}`]);
  assert.deepEqual(f.cerute, [true], "c nu deschide altă fereastră");
});

testScurt("o eroare de rețea la repetarea unei comenzi o scoate doar pe ea; celelalte pleacă", async () => {
  const s = serverComun();
  const f = fereastraManuala();
  const st = stocare("0000");
  const cadeLaRepetare = async (pin: string) => {
    if (pin === "0000") return s.comanda("mod")(pin);
    throw new Error("rețea");
  };
  const a = urmareste(cuPin(cadeLaRepetare, { stocare: st, intrebare: f.i }));
  const b = urmareste(cuPin(s.comanda("accept"), { stocare: st, intrebare: f.i }));
  const c = urmareste(cuPin(s.comanda("regula"), { stocare: st, intrebare: f.i }));
  await pasi();
  f.raspunde(PIN);
  await pasi();
  await pasi();
  assert.ok(a.gata && a.eroare instanceof Error, "comanda căzută ajunge la cine a cerut, cu eroarea");
  assert.equal((b.valoare as Response | undefined)?.status, 200);
  assert.equal((c.valoare as Response | undefined)?.status, 200);
  assert.deepEqual(s.trimise, { mod: ["0000"], accept: ["0000", PIN], regula: ["0000", PIN] });
  assert.equal(f.inchisa(), 1);
  assert.equal(f.deschisa(), false);
});

testScurt("„Renunță” după un PIN greșit, cu trei comenzi în așteptare: toate trei primesc `null`", async () => {
  const s = serverComun();
  const f = fereastraManuala();
  const st = stocare("0000");
  const toate = ["mod", "accept", "regula"].map((n) => urmareste(cuPin(s.comanda(n), { stocare: st, intrebare: f.i })));
  await pasi();
  f.raspunde("1111");
  await pasi();
  f.raspunde(null);
  await pasi();
  assert.deepEqual(
    toate.map((x) => [x.gata, x.valoare]),
    [
      [true, null],
      [true, null],
      [true, null],
    ],
  );
  assert.equal(f.inchisa(), 1);
});

testScurt("după ce coada s-a golit, o comandă refuzată mai târziu deschide din nou aceeași fereastră", async () => {
  const s = serverComun({ regula: "7777" });
  const f = fereastraManuala();
  const st = stocare("0000");
  const a = urmareste(cuPin(s.comanda("mod"), { stocare: st, intrebare: f.i }));
  await pasi();
  f.raspunde(PIN);
  await pasi();
  assert.ok(a.gata);
  assert.equal(f.inchisa(), 1);
  // PIN-ul ținut minte e acum 4321, dar ștergerea regulii cere 7777.
  const b = urmareste(cuPin(s.comanda("regula"), { stocare: st, intrebare: f.i }));
  await pasi();
  assert.deepEqual(f.cerute, [true, true], "fereastra e întrebată din nou");
  f.raspunde("7777");
  await pasi();
  assert.equal((b.valoare as Response | undefined)?.status, 200);
  assert.equal(f.inchisa(), 2);
});

// --- Runda de reparații 3 (chat): un PIN dat între timp se încearcă o dată, fără fereastră ---

testScurt("salvarea întârziată pleacă fără PIN, întrebarea deschide fereastra, PIN-ul bun o închide: refuzul salvării nu o mai deschide", async () => {
  const s = serverComun();
  const f = fereastraManuala();
  const st = stocare();
  let elibereaza!: () => void;
  const poarta = new Promise<void>((r) => (elibereaza = r));
  // Salvarea regulii: prima cerere (fără PIN) primește 401 abia după ce omul a dat PIN-ul pentru întrebare.
  const regula = urmareste(cuPin(async (pin) => (pin === "" ? poarta.then(() => s.comanda("regula")(pin)) : s.comanda("regula")(pin)), { stocare: st, intrebare: f.i }));
  const intrebare = urmareste(cuPin(s.comanda("intrebare"), { stocare: st, intrebare: f.i }));
  await pasi();
  assert.deepEqual(f.cerute, [false]);
  f.raspunde(PIN);
  await pasi();
  assert.ok(intrebare.gata);
  assert.equal(f.inchisa(), 1, "fereastra s-a închis după întrebare");
  elibereaza();
  await pasi();
  await pasi();
  assert.ok(regula.gata);
  assert.equal((regula.valoare as Response | undefined)?.status, 200);
  assert.deepEqual(f.cerute, [false], "fereastra nu se mai deschide");
  assert.equal(f.inchisa(), 1);
  assert.deepEqual(s.trimise, { intrebare: ["", PIN], regula: ["", PIN] }, "fiecare comandă pleacă o dată cu PIN-ul bun");
});

testScurt("PIN-ul ținut minte s-a schimbat între timp într-unul greșit: o repetare fără fereastră, apoi fereastra cu „PIN greșit”", async () => {
  const s = serverComun();
  const f = fereastraManuala();
  const st = stocare();
  const a = urmareste(
    cuPin(
      async (pin) => {
        // Cât pleca prima cerere, alt loc a ținut minte un PIN greșit.
        if (pin === "") st.m.set(CHEIE_PIN, "1111");
        return s.comanda("mod")(pin);
      },
      { stocare: st, intrebare: f.i },
    ),
  );
  await pasi();
  assert.deepEqual(s.trimise.mod, ["", "1111"], "o singură repetare, cu PIN-ul ținut minte acum");
  assert.deepEqual(f.cerute, [true], "fereastra spune de la început „PIN greșit”");
  f.raspunde("1111");
  await pasi();
  assert.deepEqual(s.trimise.mod, ["", "1111"], "1111 nu mai pleacă a doua oară");
  assert.deepEqual(f.cerute, [true, true]);
  f.raspunde(PIN);
  await pasi();
  assert.ok(a.gata);
  assert.deepEqual(s.trimise.mod, ["", "1111", PIN]);
});

testScurt("PIN-ul ținut minte nu s-a schimbat: nicio repetare fără fereastră", async () => {
  const s = serverComun();
  const f = fereastraManuala();
  const st = stocare("0000");
  const a = urmareste(cuPin(s.comanda("mod"), { stocare: st, intrebare: f.i }));
  await pasi();
  assert.deepEqual(s.trimise.mod, ["0000"]);
  assert.deepEqual(f.cerute, [true]);
  f.raspunde(PIN);
  await pasi();
  assert.ok(a.gata);
  assert.deepEqual(s.trimise.mod, ["0000", PIN]);
});

testScurt("fără sessionStorage (citirea aruncă): nicio repetare fără fereastră; PIN-ul dat merge pentru comenzile care așteaptă", async () => {
  const s = serverComun();
  const f = fereastraManuala();
  const blocata = {
    getItem: () => {
      throw new Error("blocat");
    },
    setItem: () => {
      throw new Error("blocat");
    },
  };
  const a = urmareste(cuPin(s.comanda("mod"), { stocare: blocata, intrebare: f.i }));
  const b = urmareste(cuPin(s.comanda("accept"), { stocare: blocata, intrebare: f.i }));
  await pasi();
  assert.deepEqual(s.trimise, { mod: [""], accept: [""] });
  assert.deepEqual(f.cerute, [false]);
  f.raspunde(PIN);
  await pasi();
  await pasi();
  assert.ok(a.gata && b.gata);
  assert.deepEqual(s.trimise, { mod: ["", PIN], accept: ["", PIN] });
  assert.equal(f.inchisa(), 1);
});

testScurt("un refuz care sosește cât fereastra e deschisă intră în așteptare, fără repetare separată", async () => {
  const s = serverComun();
  const f = fereastraManuala();
  const st = stocare();
  let elibereaza!: () => void;
  const poarta = new Promise<void>((r) => (elibereaza = r));
  const lent = urmareste(cuPin(async (pin) => (pin === "" ? poarta.then(() => s.comanda("regula")(pin)) : s.comanda("regula")(pin)), { stocare: st, intrebare: f.i }));
  const repede = urmareste(cuPin(s.comanda("intrebare"), { stocare: st, intrebare: f.i }));
  await pasi();
  // Alt loc ține minte un PIN cât fereastra e deschisă; refuzul salvării sosește acum.
  st.m.set(CHEIE_PIN, "1111");
  elibereaza();
  await pasi();
  assert.deepEqual(s.trimise.regula, [""], "fereastra e deschisă: comanda așteaptă în ea");
  f.raspunde(PIN);
  await pasi();
  await pasi();
  assert.ok(lent.gata && repede.gata);
  assert.deepEqual(s.trimise, { regula: ["", PIN], intrebare: ["", PIN] });
  assert.deepEqual(f.cerute, [false]);
});
