// Magazinul secțiunii „Agent”: tabloul, ascultătorii și comenzile, pe datele serverului.
//
// - Cât are ascultători: citește tabloul (`GET /api/server/agent`), ascultă fluxul live, bate la 5 secunde și mișcă
//   ceasul serii o dată pe secundă. Fără ascultători nu rulează nimic și nu pleacă nicio cerere; la întoarcere se
//   citește din nou totul.
// - Personalul (`posturi`) vine din tabloul operațional, ca porțile și scorul: se recitește la `operations_updated` cu
//   subiectul `operations` și, căzut, după aceleași reguli ca orice parte.
// - Bătaia: cât fluxul nu merge, citește tot tabloul. Cât merge, citește doar ce lipsește: o parte căzută la fiecare
//   bătaie (una fără endpoint, 404, la 30 s), regulile la 30 s (nu au mesaj live), ceasul cât nu se știe. Când fluxul
//   revine după ce a căzut, se citește tot tabloul.
// - Deciziile: lista dă punctul de plecare și revizia ei; fluxul live aduce fiecare schimbare; după fiecare deschidere a
//   fluxului se cer schimbările de după ultima revizie știută, ca nimic să nu se piardă. O decizie venită de două ori nu
//   se dublează, iar o versiune mai veche nu o înlocuiește pe cea nouă (`stare.ts`). O listă cu revizia mai mică decât
//   cea știută la pornirea citirii înseamnă că seara a fost golită: deciziile vechi pleacă.
// - Răspunsuri vechi: o citire pornită înainte de un mesaj live `agent` sau `clock` nu le înlocuiește; o comandă pornită
//   înainte de golirea serii nu aduce înapoi decizia ștearsă.
// - O comandă se termină și dacă nimeni nu mai ascultă. Fără răspuns (timp, rețea, 5xx) se pun la zi deciziile pe loc:
//   dacă serverul a făcut totuși ce s-a cerut, eroarea dispare; altfel butoanele rămân, cu textul ei.
//
// Ceasul și rețeaua vin din afară (`Timp`, `Transport`), ca testele să le conducă.
import { MESAJ_FARA_RASPUNS } from "./flux.ts";
import { type NumeLoc, mesajDinApi } from "./din-api.ts";
import type { ComandaDecizie, Eroare, RaspunsDecizii } from "./rute";
import { type Eveniment, TABLOU_GOL, aplica, asteaptaAccept } from "./stare.ts";
import { stareaDeciziei } from "./text.ts";
import type { CeasSerii, ComenziAgent, Decizie, InstantaneuAgent, ModAgent, Raspuns, Regula, StareAgent, TablouAgent } from "./tipuri";

export const BATAIE_MS = 5000;
/** Cât de rar se citește o parte fără endpoint (404) și regulile, care nu au mesaj live. */
export const RAR_MS = 30_000;
/** Ceasul serii se mișcă în pagină o dată pe secundă, ca timpul rămas al unei propuneri să nu sară. */
export const SECUNDA_MS = 1000;

export type ParteCeruta = "agent" | "decizii" | "porti" | "scor" | "reguli" | "posturi";
const TOATE: ParteCeruta[] = ["agent", "decizii", "porti", "scor", "reguli", "posturi"];

export type Transport = {
  /** Tabloul, cu părțile cerute (`null`: toate; `[]`: doar ceasul). Aruncă dacă ruta nu răspunde cu un tablou. */
  citeste(parti: ParteCeruta[] | null): Promise<InstantaneuAgent>;
  /** Deciziile schimbate după o revizie. Aruncă dacă ruta nu răspunde. */
  citesteDupa(revizie: number): Promise<RaspunsDecizii>;
  /** O comandă spre o rută a panoului; întoarce corpul JSON al răspunsului sau `null`. Aruncă fără legătură. */
  trimite(cale: string, metoda: "POST" | "DELETE", corp?: unknown): Promise<unknown>;
  /** Fluxul live: îl ține deschis (și îl redeschide) până la funcția întoarsă. */
  flux(pe: { mesaj(nume: string, date: unknown): void; deschis(): void; inchis(): void }): () => void;
};

export type Timp = {
  /** Rulează `f` după `ms`; întoarce oprirea. */
  programeaza(ms: number, f: () => void): () => void;
  /** Ceasul real, în ms. */
  acum(): number;
};

/** Omul a renunțat în fereastra PIN-ului: nimic nu a plecat, nimic de spus. */
const ANULAT: Raspuns = { ok: false, mesaj: "", anulat: true };

/** Erorile după care nu se știe dacă serverul a făcut comanda: se pun la zi deciziile înainte de a spune ceva. */
const NESIGURE: ReadonlySet<Eroare["cod"]> = new Set(["timp", "retea", "server", "forma"]);

type RaspunsRuta = { ok: true; decizie?: Decizie; mod?: ModAgent; stare?: StareAgent; regula?: unknown } | Eroare;

/** O regulă din răspunsul rutei: forma modelului de vedere, altfel nimic. */
const regulaDinRuta = (x: unknown): Regula | null => {
  if (typeof x !== "object" || x === null) return null;
  const r = x as Record<string, unknown>;
  const sursa = r.sursa === "chat" || r.sursa === "panou" ? r.sursa : null;
  return typeof r.id === "string" && typeof r.text === "string" ? { id: r.id, text: r.text, sursa } : null;
};

/** Un răspuns de la rutele panoului: `{ ok }`, cu textul erorii la eșec. Altceva înseamnă că ruta nu a răspuns. */
function raspunsRuta(x: unknown): RaspunsRuta | null {
  if (typeof x !== "object" || x === null || !("ok" in x)) return null;
  const r = x as RaspunsRuta;
  if (r.ok === true) return r;
  return r.ok === false && typeof r.text === "string" ? r : null;
}

/**
 * `parti`: ce citește magazinul (implicit tot tabloul). Angajatul (`/user`) citește doar `posturi`: nu are secțiunea
 * „Agent”, deci nu cere deciziile, modul sau regulile.
 */
export function creeazaMagazin(transport: Transport, timp: Timp, numeLoc?: NumeLoc, citite: readonly ParteCeruta[] = TOATE) {
  const toate = TOATE.filter((p) => citite.includes(p));
  let tablou = TABLOU_GOL;
  const ascultatori = new Set<() => void>();

  /** Revizia până la care deciziile sunt știute sigur; `null` înainte de prima listă. */
  let revizie: number | null = null;
  /** Ultima citire a ceasului serii și momentul real al ei. */
  let ceas: { c: CeasSerii; la: number } | null = null;
  /** Crește la golirea serii: o citire sau o comandă pornită înainte nu mai aduce decizii șterse. */
  let epoca = 0;
  /** Cresc la fiecare mesaj live `agent` (și la un mod schimbat de om) și `clock`: o citire pornită înainte e mai veche. */
  let versiuneAgent = 0;
  let versiuneCeas = 0;
  /**
   * Crește când se termină o adăugare sau o ștergere de regulă din pagină: o listă a regulilor citită de o cerere
   * pornită înainte nu o știe, deci nu se folosește (altfel regula salvată ar dispărea până la citirea următoare).
   */
  let versiuneReguli = 0;

  let fluxDeschis = false;
  /** Fluxul a căzut de la ultima deschidere: la revenire se citește tot tabloul. */
  let fluxCazut = false;
  /** După deschiderea fluxului, schimbările de după `revizie` au fost citite: de acum, fluxul ține revizia la zi. */
  let laZi = false;
  let opresteFlux: (() => void) | null = null;
  let opresteBataia: (() => void) | null = null;
  let opresteSecunda: (() => void) | null = null;

  /** Părțile căzute la ultima citire: când a pornit citirea și dacă serverul nu are endpoint-ul (404). */
  const cazute = new Map<ParteCeruta, { la: number; neimplementat: boolean }>();
  /** Când a pornit ultima citire a fiecărei părți. */
  const citita = new Map<ParteCeruta, number>();

  const trimite = (ev: Eveniment) => {
    const nou = aplica(tablou, ev);
    if (nou === tablou) return;
    tablou = nou;
    for (const f of ascultatori) f();
  };

  /** Ceasul serii de acum: ultima citire, mers mai departe cu timpul real scurs și viteza lui. */
  const ceasAcum = (): CeasSerii | null =>
    ceas && { ...ceas.c, acumMs: ceas.c.acumMs + (ceas.c.merge ? (timp.acum() - ceas.la) * ceas.c.viteza : 0) };

  // --- Citirile, câte una deodată: ce se cere între timp se adună într-o singură citire următoare. ---
  let inCurs = false;
  let urmatoarea: Set<ParteCeruta> | null = null;

  function cere(parti: ParteCeruta[]) {
    if (inCurs) {
      urmatoarea = new Set([...(urmatoarea ?? []), ...parti]);
      return;
    }
    inCurs = true;
    void citeste(parti).finally(() => {
      inCurs = false;
      const u = urmatoarea;
      urmatoarea = null;
      if (u && ascultatori.size > 0) cere([...u]);
    });
  }

  async function citeste(parti: ParteCeruta[]) {
    const e = epoca;
    const va = versiuneAgent;
    const vc = versiuneCeas;
    const vr = versiuneReguli;
    const revizieLaPornire = revizie;
    const pornita = timp.acum();
    for (const p of parti) citita.set(p, pornita);
    let inst: InstantaneuAgent;
    try {
      inst = await transport.citeste(parti.length === TOATE.length ? null : parti);
    } catch {
      // Ruta panoului nu răspunde: fiecare parte cerută spune asta, nimic nu se arată ca zero.
      const lipsa = { ok: false as const, text: "panoul nu primește date de la server" };
      inst = { ceas: null, simulat: null };
      for (const p of parti) inst[p] = lipsa;
      if (parti.includes("agent")) inst.agent = { ok: false, text: "panoul nu primește date de la server." };
    }
    inst = { ...inst };
    // Un mesaj live venit cât citirea era pe drum e mai nou decât ea.
    if (vc !== versiuneCeas) inst.ceas = null;
    if (va !== versiuneAgent) delete inst.agent;
    if (vr !== versiuneReguli) delete inst.reguli;
    // O golire a serii în timpul citirii: lista e dinainte, deci nu se folosește; urmează alta.
    if (e !== epoca) delete inst.decizii;
    for (const p of TOATE) {
      const x = inst[p];
      if (!x) continue;
      if (x.ok) cazute.delete(p);
      else cazute.set(p, { la: pornita, neimplementat: x.neimplementat === true });
    }
    if (inst.ceas) ceas = { c: inst.ceas, la: timp.acum() };
    if (inst.decizii?.ok) {
      const r = inst.decizii.date.revizie;
      // Revizia de pe server nu scade niciodată; o listă sub ce știam la pornire vine după o golire a serii.
      if (revizieLaPornire !== null && r < revizieLaPornire) {
        epoca++;
        trimite({ fel: "decizii_golite" });
        revizie = r;
      } else revizie = Math.max(revizie ?? 0, r);
    }
    trimite({ fel: "instantaneu", inst });
    if (fluxDeschis && !laZi && inst.decizii?.ok) void puneLaZi();
  }

  /** Schimbările deciziilor de după ultima revizie știută. O singură punere la zi deodată. */
  let puneLaZiInCurs: Promise<void> | null = null;
  function puneLaZi(): Promise<void> {
    if (revizie === null) return Promise.resolve();
    puneLaZiInCurs ??= (async () => {
      const e = epoca;
      try {
        const r = await transport.citesteDupa(revizie!);
        if (!r.ok || e !== epoca) return;
        trimite({ fel: "decizii_dupa", decizii: r.decizii, necitite: r.necitite });
        revizie = Math.max(revizie ?? 0, r.revizie);
        laZi = fluxDeschis;
      } catch {
        // Se încearcă din nou la următoarea bătaie.
      } finally {
        puneLaZiInCurs = null;
      }
    })();
    return puneLaZiInCurs;
  }

  /** Deciziile puse la zi acum, după o comandă fără răspuns: o punere la zi pornită înainte nu ajunge. */
  async function recupereaza() {
    if (puneLaZiInCurs) await puneLaZiInCurs;
    if (revizie === null) await citeste(["decizii"]);
    else await puneLaZi();
  }

  function mesaj(nume: string, date: unknown) {
    const m = mesajDinApi(nume, date, { numeLoc });
    if (!m) return;
    switch (m.fel) {
      case "decizie":
        trimite({ fel: "decizie_noua", decizie: m.decizie });
        if (laZi && m.decizie.revizie !== undefined) revizie = Math.max(revizie ?? 0, m.decizie.revizie);
        return;
      case "decizie_necitita":
        trimite({ fel: "decizie_necitita", id: m.id });
        return;
      case "agent":
        versiuneAgent++;
        trimite({ fel: "stare_agent", mod: m.mod, stare: m.stare });
        return;
      case "operatiuni": {
        if (m.golite) {
          epoca++;
          trimite({ fel: "decizii_golite" });
        }
        const ce: [boolean, ParteCeruta][] = [
          [m.golite, "decizii"],
          [m.porti, "porti"],
          [m.scor, "scor"],
          [m.posturi, "posturi"],
        ];
        const parti = ce.filter(([da, p]) => da && toate.includes(p)).map(([, p]) => p);
        if (parti.length > 0) cere(parti);
        return;
      }
      case "ceas":
        versiuneCeas++;
        ceas = { c: m.ceas, la: timp.acum() };
        trimite({ fel: "ceas", ceas: m.ceas });
    }
  }

  function bate() {
    const acum = timp.acum();
    const de = new Set<ParteCeruta>();
    if (!fluxDeschis) for (const p of toate) de.add(p);
    else {
      for (const p of cazute.keys()) de.add(p);
      if (toate.includes("reguli") && acum - (citita.get("reguli") ?? -Infinity) >= RAR_MS) de.add("reguli");
      if (!laZi) void puneLaZi();
    }
    // O parte pe care serverul nu o are încă (404) se cere doar la 30 s.
    for (const [p, c] of cazute) if (c.neimplementat && acum - c.la < RAR_MS) de.delete(p);
    if (de.size > 0) cere([...de]);
    else if (!ceas) cere([]);
    opresteBataia = timp.programeaza(BATAIE_MS, bate);
  }

  function secunda() {
    const c = ceasAcum();
    if (c) trimite({ fel: "ceas", ceas: c });
    opresteSecunda = timp.programeaza(SECUNDA_MS, secunda);
  }

  function porneste() {
    cere(toate);
    opresteFlux = transport.flux({
      mesaj,
      deschis() {
        fluxDeschis = true;
        laZi = false;
        if (fluxCazut) {
          // Cât a lipsit fluxul s-a putut schimba orice: tot tabloul, apoi schimbările deciziilor.
          fluxCazut = false;
          cere(toate);
        } else void puneLaZi();
      },
      inchis() {
        fluxDeschis = false;
        fluxCazut = true;
        laZi = false;
      },
    });
    opresteBataia = timp.programeaza(BATAIE_MS, bate);
    opresteSecunda = timp.programeaza(SECUNDA_MS, secunda);
  }

  function opreste() {
    opresteFlux?.();
    opresteBataia?.();
    opresteSecunda?.();
    opresteFlux = opresteBataia = opresteSecunda = null;
    fluxDeschis = laZi = fluxCazut = false;
  }

  // --- Comenzile ---

  async function trimiteComanda(cale: string, metoda: "POST" | "DELETE", corp?: unknown): Promise<RaspunsRuta | null> {
    try {
      return raspunsRuta(await transport.trimite(cale, metoda, corp));
    } catch {
      return null;
    }
  }

  const gaseste = (id: string) => tablou.decizii.find((d) => d.id === id) ?? null;
  /** Serverul a schimbat decizia: o revizie nouă sau altă stare. */
  const schimbata = (inainte: Decizie | null, dupa: Decizie | null) =>
    !!inainte && !!dupa && (dupa.revizie !== inainte.revizie || stareaDeciziei(dupa) !== stareaDeciziei(inainte));

  const peDecizie = (comanda: ComandaDecizie) => async (decizieId: string): Promise<Raspuns> => {
    const e = epoca;
    const inainte = gaseste(decizieId);
    const r = await trimiteComanda(`/api/server/agent/decizii/${encodeURIComponent(decizieId)}/${comanda}`, "POST", {});
    if (r && !r.ok && r.cod === "anulat") return ANULAT;
    // Seara a fost golită cât comanda era pe drum: decizia nu mai există în pagină, răspunsul nu o aduce înapoi.
    if (e !== epoca) return { ok: true };
    // Și la 409 vine decizia proaspătă, ca omul să vadă de ce nu se mai poate.
    if (r?.decizie) trimite({ fel: "decizie_noua", decizie: r.decizie });
    if (r?.ok) return { ok: true };
    if (r && r.cod === "negasit") {
      // Cardul rămâne, fără butoane, și spune că serverul nu mai are decizia; nu e o eroare de arătat lângă butoane.
      trimite({ fel: "decizie_negasita", decizieId });
      return { ok: true };
    }
    if (!r || NESIGURE.has(r.cod)) {
      await recupereaza();
      if (e !== epoca) return { ok: true };
      if (schimbata(inainte, gaseste(decizieId))) return { ok: true };
    }
    // Revizia de acum a deciziei: când vine una mai nouă, mesajul nu mai stă lângă ea.
    const revizieAcum = gaseste(decizieId)?.revizie;
    return { ok: false, mesaj: r ? r.text : MESAJ_FARA_RASPUNS, ...(revizieAcum !== undefined && { revizie: revizieAcum }) };
  };

  const comenzi: ComenziAgent = {
    accepta: peDecizie("accepta"),
    respinge: peDecizie("respinge"),
    anuleaza: peDecizie("anuleaza"),
    // Modul și regulile au paza în magazin, nu în componentă: dacă omul pleacă din secțiune și revine cât cererea e pe
    // drum, comutatorul și rândul arată că așteaptă, iar a doua cerere nu pleacă (întoarce „anulat”, fără mesaj).
    async schimbaModul(mod) {
      if (tablou.modInZbor !== null) return ANULAT;
      trimite({ fel: "zbor_mod", mod });
      try {
        const r = await trimiteComanda("/api/server/agent/mod", "POST", { mod });
        if (!r) return { ok: false, mesaj: MESAJ_FARA_RASPUNS };
        if (!r.ok && r.cod === "anulat") return ANULAT;
        if (!r.ok) return { ok: false, mesaj: r.text };
        if (r.mod && r.stare) {
          versiuneAgent++;
          trimite({ fel: "stare_agent", mod: r.mod, stare: r.stare });
        }
        return { ok: true };
      } finally {
        trimite({ fel: "zbor_mod", mod: null });
      }
    },
    async stergeRegula(id) {
      if (tablou.reguliInZbor.includes(id)) return ANULAT;
      trimite({ fel: "zbor_regula", id, inZbor: true });
      try {
        const r = await trimiteComanda(`/api/server/agent/reguli/${encodeURIComponent(id)}`, "DELETE");
        if (!r) return { ok: false, mesaj: MESAJ_FARA_RASPUNS };
        if (!r.ok && r.cod === "anulat") return ANULAT;
        // O regulă pe care serverul nu o mai are este ștearsă: asta voia omul.
        if (r.ok || r.cod === "negasit") {
          trimite({ fel: "sterge_regula", id });
          return { ok: true };
        }
        return { ok: false, mesaj: r.text };
      } finally {
        versiuneReguli++;
        trimite({ fel: "zbor_regula", id, inZbor: false });
      }
    },
  };

  /**
   * Salvează o regulă propusă în chat. Ruta întoarce regula, care intră în listă pe loc, fără o citire nouă; o listă
   * citită mai târziu o aduce o singură dată (`stare.ts`).
   */
  async function adaugaRegula(text: string): Promise<Raspuns> {
    const r = await trimiteComanda("/api/server/agent/reguli", "POST", { text });
    versiuneReguli++;
    if (!r) return { ok: false, mesaj: MESAJ_FARA_RASPUNS };
    if (!r.ok && r.cod === "anulat") return ANULAT;
    if (!r.ok) return { ok: false, mesaj: r.text };
    const regula = regulaDinRuta(r.regula);
    if (!regula) return { ok: false, mesaj: MESAJ_FARA_RASPUNS };
    trimite({ fel: "regula_noua", regula });
    return { ok: true };
  }

  return {
    stare: () => tablou,
    adaugaRegula,
    abonare(f: () => void) {
      ascultatori.add(f);
      if (ascultatori.size === 1) porneste();
      return () => {
        if (!ascultatori.delete(f)) return;
        if (ascultatori.size === 0) opreste();
      };
    },
    comenzi,
    asteaptaAccept: () => asteaptaAccept(tablou),
  };
}

export type Magazin = ReturnType<typeof creeazaMagazin>;

/**
 * Magazinul creat abia la prima abonare, nu la încărcarea modulului: cu secțiunea oprită (`AGENT_UI` nesetat) nimeni
 * nu se abonează, deci nu se creează nimic, nu pleacă nicio cerere și nu pornește niciun timer.
 */
export function magazinLenes(fabrica: () => Magazin) {
  let m: Magazin | null = null;
  const ia = () => (m ??= fabrica());
  const comenzi: ComenziAgent = {
    accepta: (id) => ia().comenzi.accepta(id),
    respinge: (id) => ia().comenzi.respinge(id),
    anuleaza: (id) => ia().comenzi.anuleaza(id),
    schimbaModul: (mod) => ia().comenzi.schimbaModul(mod),
    stergeRegula: (id) => ia().comenzi.stergeRegula(id),
  };
  return {
    stare: (): TablouAgent => m?.stare() ?? TABLOU_GOL,
    adaugaRegula: (text: string) => ia().adaugaRegula(text),
    abonare: (f: () => void) => ia().abonare(f),
    comenzi,
  };
}
