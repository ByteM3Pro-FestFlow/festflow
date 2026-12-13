// Conversația din chatul „Întreabă agentul”: ce s-a întrebat, ce a răspuns agentul și în ce stare e fiecare răspuns.
// Pur: rețeaua și ceasul stau în `chat-magazin.ts`. Un eveniment care nu se potrivește întoarce aceeași conversație.
//
// - Serverul nu ține conversația, deci la fiecare întrebare pleacă tot istoricul: doar schimburile încheiate (`gata`,
//   cu text), în ordine, apoi întrebarea nouă. Un schimb oprit, eșuat sau indisponibil rămâne pe ecran, dar nu pleacă.
// - Un singur răspuns e în zbor; mesajele pentru un schimb care nu mai e în zbor se ignoră.
import type { MesajPanou } from "./chat-flux.ts";

export type StareRaspuns = "asteapta" | "scrie" | "gata" | "oprit" | "esuat" | "indisponibil";
export type StareRegulaPropusa = { fel: "propusa" } | { fel: "se_salveaza" } | { fel: "salvata" } | { fel: "renuntat" } | { fel: "eroare"; text: string };

export type Schimb = {
  /** Crește la fiecare trimitere, deci un mesaj întârziat al unui schimb vechi nu nimerește unul nou. */
  id: number;
  intrebare: string;
  raspuns: string;
  stare: StareRaspuns;
  regula: { text: string; stare: StareRegulaPropusa } | null;
  /** Deciziile pe care s-a sprijinit răspunsul, fără dubluri. */
  decizii: string[];
};

export type Conversatie = { schimburi: Schimb[]; inZbor: number | null; urmator: number };

/** Un mesaj al conversației, în cuvintele panoului (ruta îl scrie în cuvintele contractului). */
export type MesajConversatie = { rol: "om" | "agent"; text: string };

export type EvChat =
  | { fel: "trimite"; text: string }
  | { fel: "reincearca" }
  | { fel: "flux"; id: number; mesaj: MesajPanou }
  /** Legătura a căzut, ruta a răspuns cu o eroare sau fluxul s-a terminat fără `done`. */
  | { fel: "rupt"; id: number }
  /** Ruta a răspuns 503: agentul nu este disponibil. */
  | { fel: "indisponibil"; id: number }
  | { fel: "opreste" }
  | { fel: "noua" }
  | { fel: "regula"; id: number; pas: "salveaza" | "salvata" | "renunta" }
  | { fel: "regula_eroare"; id: number; text: string };

/** Din contract (`ChatRequest`, `ChatMessage`). */
export const LIMITA_MESAJE = 40;
export const LIMITA_TEXT = 4000;
/** Cât text dintr-un răspuns se arată; peste, răspunsul se oprește ca eșuat. */
export const LIMITA_RASPUNS = 20_000;

export const CONVERSATIE_GOALA: Conversatie = { schimburi: [], inZbor: null, urmator: 1 };

const incheiat = (s: Schimb) => s.stare === "gata" && s.raspuns !== "";

/** Istoricul de trimis înaintea unei întrebări: schimburile încheiate dintre primele `n`. */
const istoric = (schimburi: Schimb[]): MesajConversatie[] =>
  schimburi.filter(incheiat).flatMap((s) => [
    { rol: "om" as const, text: s.intrebare },
    { rol: "agent" as const, text: s.raspuns },
  ]);

const preaMulte = (schimburi: Schimb[]) => schimburi.filter(incheiat).length * 2 + 1 > LIMITA_MESAJE;

/** Conversația nu mai primește întrebări: istoricul și întrebarea nouă ar trece de 40 de mesaje. */
export const laLimita = (c: Conversatie) => preaMulte(c.schimburi);

/** Mesajele pentru schimbul în zbor: istoricul de dinaintea lui și întrebarea lui. `null` fără nimic în zbor. */
export function deTrimis(c: Conversatie): MesajConversatie[] | null {
  const i = c.schimburi.findIndex((s) => s.id === c.inZbor);
  if (i < 0) return null;
  return [...istoric(c.schimburi.slice(0, i)), { rol: "om", text: c.schimburi[i].intrebare }];
}

/** „Încearcă din nou” se arată doar pe ultimul schimb, eșuat sau indisponibil, cât nimic nu e în zbor. */
export function poateReincerca(c: Conversatie, id: number): boolean {
  const ultimul = c.schimburi.at(-1);
  return c.inZbor === null && ultimul?.id === id && (ultimul.stare === "esuat" || ultimul.stare === "indisponibil");
}

const nou = (id: number, intrebare: string): Schimb => ({ id, intrebare, raspuns: "", stare: "asteapta", regula: null, decizii: [] });

/** Schimbă schimbul cu id-ul dat; `null` din `f` lasă conversația neatinsă. */
function inSchimb(c: Conversatie, id: number, f: (s: Schimb) => Schimb | null, extra: Partial<Conversatie> = {}): Conversatie {
  const i = c.schimburi.findIndex((s) => s.id === id);
  if (i < 0) return c;
  const s = f(c.schimburi[i]);
  if (!s) return c;
  const schimburi = [...c.schimburi];
  schimburi[i] = s;
  return { ...c, ...extra, schimburi };
}

/** Schimbul în zbor se încheie cu starea dată. */
const incheie = (c: Conversatie, id: number, f: (s: Schimb) => Schimb) =>
  c.inZbor !== id ? c : inSchimb(c, id, f, { inZbor: null });

function dinFlux(c: Conversatie, id: number, m: MesajPanou): Conversatie {
  if (c.inZbor !== id) return c;
  switch (m.fel) {
    case "delta": {
      const raspuns = (c.schimburi.find((s) => s.id === id)?.raspuns ?? "") + m.text;
      // Peste limită: se păstrează primele 20 000 de caractere, iar răspunsul se oprește.
      return raspuns.length > LIMITA_RASPUNS
        ? incheie(c, id, (s) => ({ ...s, raspuns: raspuns.slice(0, LIMITA_RASPUNS), stare: "esuat" }))
        : inSchimb(c, id, (s) => ({ ...s, raspuns, stare: "scrie" }));
    }
    case "propunere":
      return inSchimb(c, id, (s) => ({ ...s, regula: { text: m.text, stare: { fel: "propusa" } } }));
    case "gata":
      return incheie(c, id, (s) => ({
        ...s,
        stare: s.raspuns === "" && !s.regula ? "esuat" : "gata",
        decizii: [...new Set(m.decizii)],
      }));
    case "eroare":
      return incheie(c, id, (s) => ({ ...s, stare: m.cod === "indisponibil" ? "indisponibil" : "esuat" }));
  }
}

/** Pașii regulii propuse: se salvează doar la clic, iar cât se salvează nu se mai poate apăsa nimic. */
function pasRegula(s: Schimb, pas: "salveaza" | "salvata" | "renunta" | { eroare: string }): Schimb | null {
  if (!s.regula) return null;
  const acum = s.regula.stare.fel;
  const liber = acum === "propusa" || acum === "eroare";
  let stare: StareRegulaPropusa;
  if (pas === "salveaza" && liber) stare = { fel: "se_salveaza" };
  else if (pas === "renunta" && liber) stare = { fel: "renuntat" };
  else if (pas === "salvata" && acum === "se_salveaza") stare = { fel: "salvata" };
  else if (typeof pas === "object" && acum === "se_salveaza") stare = { fel: "eroare", text: pas.eroare };
  else return null;
  return { ...s, regula: { ...s.regula, stare } };
}

export function pasChat(c: Conversatie, ev: EvChat): Conversatie {
  switch (ev.fel) {
    case "trimite": {
      const text = ev.text.trim();
      if (c.inZbor !== null || text === "" || text.length > LIMITA_TEXT || laLimita(c)) return c;
      return { schimburi: [...c.schimburi, nou(c.urmator, text)], inZbor: c.urmator, urmator: c.urmator + 1 };
    }
    case "reincearca": {
      const ultimul = c.schimburi.at(-1);
      if (!ultimul || !poateReincerca(c, ultimul.id) || preaMulte(c.schimburi.slice(0, -1))) return c;
      return { schimburi: [...c.schimburi.slice(0, -1), nou(c.urmator, ultimul.intrebare)], inZbor: c.urmator, urmator: c.urmator + 1 };
    }
    case "flux":
      return dinFlux(c, ev.id, ev.mesaj);
    case "rupt":
      return incheie(c, ev.id, (s) => ({ ...s, stare: "esuat" }));
    case "indisponibil":
      return incheie(c, ev.id, (s) => ({ ...s, stare: "indisponibil" }));
    case "opreste":
      return c.inZbor === null ? c : incheie(c, c.inZbor, (s) => ({ ...s, stare: "oprit" }));
    case "noua":
      return c.schimburi.length === 0 && c.inZbor === null ? c : { ...c, schimburi: [], inZbor: null };
    case "regula":
      return inSchimb(c, ev.id, (s) => pasRegula(s, ev.pas));
    case "regula_eroare":
      return inSchimb(c, ev.id, (s) => pasRegula(s, { eroare: ev.text }));
  }
}

/** De la câte caractere se arată numărătorul de sub câmpul întrebării. */
export const PRAG_NUMARATOR = 3500;

/** Grupele de trei cifre se despart cu un spațiu care nu se rupe: „3 812”. */
const cuSpatii = (n: number) => String(n).replace(/\B(?=(\d{3})+(?!\d))/g, " ");

/** Numărătorul întrebării, „3 812 / 4 000”; nimic sub prag. */
export const textNumarator = (lungime: number) => (lungime < PRAG_NUMARATOR ? "" : `${cuSpatii(lungime)} / ${cuSpatii(LIMITA_TEXT)}`);
