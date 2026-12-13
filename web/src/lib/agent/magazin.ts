// Magazinul secțiunii „Agent”: tabloul, ascultătorii și comenzile, pe datele serverului.
//
// - Cât are ascultători: citește tabloul (`GET /api/server/agent`), ascultă fluxul live și bate la 5 secunde. Bătaia
//   pune la zi termenele propunerilor și, cât fluxul nu merge, citește din nou tot tabloul. Fără ascultători nu rulează
//   nimic: fluxul se închide, bătaia se oprește. La întoarcere se citește din nou totul.
// - Deciziile: lista dă punctul de plecare și revizia ei; fluxul live aduce fiecare schimbare; la fiecare deschidere a
//   fluxului se cer schimbările de după ultima revizie știută, ca nimic din timpul cât fluxul a căzut să nu se piardă.
//   O decizie venită de două ori (pe flux și în listă) nu se dublează, iar o versiune mai veche nu o înlocuiește pe
//   cea nouă (`stare.ts`).
// - O comandă trimisă se termină și dacă nimeni nu mai ascultă: răspunsul serverului înlocuiește decizia, modul sau
//   regula; un eșec întoarce textul rutei, pe care componenta îl arată lângă butoane.
//
// Ceasul și rețeaua vin din afară (`Timp`, `Transport`), ca testele să le conducă.
import { MESAJ_FARA_RASPUNS } from "./flux.ts";
import { type NumeLoc, mesajDinApi } from "./din-api.ts";
import type { ComandaDecizie, Eroare, RaspunsDecizii } from "./rute";
import { type Eveniment, TABLOU_GOL, aplica, asteaptaAccept } from "./stare.ts";
import type { CeasSerii, ComenziAgent, Decizie, InstantaneuAgent, ModAgent, Raspuns, Regula, StareAgent, TablouAgent } from "./tipuri";

export const BATAIE_MS = 5000;

export type ParteCeruta = "agent" | "decizii" | "porti" | "scor" | "reguli";
const TOATE: ParteCeruta[] = ["agent", "decizii", "porti", "scor", "reguli"];

export type Transport = {
  /** Tabloul, cu părțile cerute (`null`: toate). Aruncă dacă ruta nu răspunde cu un tablou. */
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

type RaspunsRuta = { ok: true; decizie?: Decizie; mod?: ModAgent; stare?: StareAgent; regula?: unknown } | Eroare;

/** O regulă din răspunsul rutei: forma modelului de vedere, altfel nimic. */
const regulaDinRuta = (x: unknown): Regula | null => {
  if (typeof x !== "object" || x === null) return null;
  const r = x as Record<string, unknown>;
  return typeof r.id === "string" && typeof r.text === "string" && typeof r.adaugataLa === "string" ? { id: r.id, text: r.text, adaugataLa: r.adaugataLa } : null;
};

/** Un răspuns de la rutele panoului: `{ ok }`, cu textul erorii la eșec. Altceva înseamnă că ruta nu a răspuns. */
function raspunsRuta(x: unknown): RaspunsRuta | null {
  if (typeof x !== "object" || x === null || !("ok" in x)) return null;
  const r = x as RaspunsRuta;
  if (r.ok === true) return r;
  return r.ok === false && typeof r.text === "string" ? r : null;
}

export function creeazaMagazin(transport: Transport, timp: Timp, numeLoc?: NumeLoc) {
  let tablou = TABLOU_GOL;
  const ascultatori = new Set<() => void>();

  /** Revizia până la care deciziile sunt știute sigur; `null` înainte de prima listă. */
  let revizie: number | null = null;
  /** Ultima citire a ceasului serii și momentul real al ei. */
  let ceas: { c: CeasSerii; la: number } | null = null;
  /** Crește la golirea serii: o citire pornită înainte nu mai aduce decizii șterse. */
  let epoca = 0;

  let fluxDeschis = false;
  /** După deschiderea fluxului, schimbările de după `revizie` au fost citite: de acum, fluxul ține revizia la zi. */
  let laZi = false;
  let opresteFlux: (() => void) | null = null;
  let opresteBataia: (() => void) | null = null;

  const trimite = (ev: Eveniment) => {
    const nou = aplica(tablou, ev);
    if (nou === tablou) return;
    tablou = nou;
    for (const f of ascultatori) f();
  };

  const acumMs = () => (ceas ? ceas.c.acumMs + (ceas.c.merge ? (timp.acum() - ceas.la) * ceas.c.viteza : 0) : null);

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
    if (inst.ceas) ceas = { c: inst.ceas, la: timp.acum() };
    // O golire a serii în timpul citirii: lista e dinainte, deci nu se folosește; urmează alta.
    if (e !== epoca) inst = { ...inst, decizii: undefined };
    if (inst.decizii?.ok) revizie = Math.max(revizie ?? 0, inst.decizii.date.revizie);
    trimite({ fel: "instantaneu", inst });
    if (fluxDeschis && !laZi && inst.decizii?.ok) void puneLaZi();
  }

  /** Schimbările deciziilor de după ultima revizie știută, după ce fluxul s-a (re)deschis. */
  let puneLaZiInCurs = false;
  async function puneLaZi() {
    if (revizie === null || puneLaZiInCurs) return;
    puneLaZiInCurs = true;
    const e = epoca;
    try {
      const r = await transport.citesteDupa(revizie);
      if (!r.ok || e !== epoca) return;
      trimite({ fel: "decizii_dupa", decizii: r.decizii });
      revizie = Math.max(revizie ?? 0, r.revizie);
      laZi = fluxDeschis;
    } catch {
      // Se încearcă din nou la următoarea bătaie.
    } finally {
      puneLaZiInCurs = false;
    }
  }

  function mesaj(nume: string, date: unknown) {
    const m = mesajDinApi(nume, date, { acumMs: acumMs(), numeLoc });
    if (!m) return;
    switch (m.fel) {
      case "decizie":
        trimite({ fel: "decizie_noua", decizie: m.decizie });
        if (laZi && m.decizie.revizie !== undefined) revizie = Math.max(revizie ?? 0, m.decizie.revizie);
        return;
      case "agent":
        trimite({ fel: "stare_agent", mod: m.mod, stare: m.stare });
        return;
      case "operatiuni": {
        if (m.golite) {
          epoca++;
          trimite({ fel: "decizii_golite" });
        }
        const parti: ParteCeruta[] = [...(m.golite ? ["decizii" as const] : []), ...(m.porti ? ["porti" as const] : []), ...(m.scor ? ["scor" as const] : [])];
        if (parti.length > 0) cere(parti);
        return;
      }
      case "ceas":
        ceas = { c: m.ceas, la: timp.acum() };
        trimite({ fel: "termene", acumMs: m.ceas.acumMs });
    }
  }

  function bate() {
    const acum = acumMs();
    if (acum !== null) trimite({ fel: "termene", acumMs: acum });
    if (!fluxDeschis) cere(TOATE);
    else if (!laZi) void puneLaZi();
    opresteBataia = timp.programeaza(BATAIE_MS, bate);
  }

  function porneste() {
    cere(TOATE);
    opresteFlux = transport.flux({
      mesaj,
      deschis() {
        fluxDeschis = true;
        laZi = false;
        void puneLaZi();
      },
      inchis() {
        fluxDeschis = false;
        laZi = false;
      },
    });
    opresteBataia = timp.programeaza(BATAIE_MS, bate);
  }

  function opreste() {
    opresteFlux?.();
    opresteBataia?.();
    opresteFlux = opresteBataia = null;
    fluxDeschis = laZi = false;
  }

  // --- Comenzile ---

  async function trimiteComanda(cale: string, metoda: "POST" | "DELETE", corp?: unknown): Promise<RaspunsRuta | null> {
    try {
      return raspunsRuta(await transport.trimite(cale, metoda, corp));
    } catch {
      return null;
    }
  }

  const peDecizie = (comanda: ComandaDecizie) => async (decizieId: string): Promise<Raspuns> => {
    const r = await trimiteComanda(`/api/server/agent/decizii/${encodeURIComponent(decizieId)}/${comanda}`, "POST", {});
    if (!r) return { ok: false, mesaj: MESAJ_FARA_RASPUNS };
    // Și la 409 vine decizia proaspătă, ca omul să vadă de ce nu se mai poate.
    if (r.decizie) trimite({ fel: "decizie_noua", decizie: r.decizie });
    return r.ok ? { ok: true } : { ok: false, mesaj: r.text };
  };

  const comenzi: ComenziAgent = {
    accepta: peDecizie("accepta"),
    respinge: peDecizie("respinge"),
    anuleaza: peDecizie("anuleaza"),
    async schimbaModul(mod) {
      const r = await trimiteComanda("/api/server/agent/mod", "POST", { mod });
      if (!r) return { ok: false, mesaj: MESAJ_FARA_RASPUNS };
      if (!r.ok) return { ok: false, mesaj: r.text };
      if (r.mod && r.stare) trimite({ fel: "stare_agent", mod: r.mod, stare: r.stare });
      return { ok: true };
    },
    async stergeRegula(id) {
      const r = await trimiteComanda(`/api/server/agent/reguli/${encodeURIComponent(id)}`, "DELETE");
      if (!r) return { ok: false, mesaj: MESAJ_FARA_RASPUNS };
      // O regulă pe care serverul nu o mai are este ștearsă: asta voia omul.
      if (r.ok || r.cod === "negasit") {
        trimite({ fel: "sterge_regula", id });
        return { ok: true };
      }
      return { ok: false, mesaj: r.text };
    },
  };

  /**
   * Salvează o regulă propusă în chat. Ruta întoarce regula, care intră în listă pe loc, fără o citire nouă; o listă
   * citită mai târziu o aduce o singură dată (`stare.ts`).
   */
  async function adaugaRegula(text: string): Promise<Raspuns> {
    const r = await trimiteComanda("/api/server/agent/reguli", "POST", { text });
    if (!r) return { ok: false, mesaj: MESAJ_FARA_RASPUNS };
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
