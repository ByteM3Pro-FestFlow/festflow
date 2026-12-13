// Conversația din chatul „Întreabă agentul”: ce s-a întrebat, ce a răspuns agentul și în ce stare e fiecare răspuns.
// Pur: rețeaua și ceasul stau în `chat-magazin.ts`. Un eveniment care nu se potrivește întoarce aceeași conversație.
//
// - Serverul nu ține conversația, deci la fiecare întrebare pleacă tot istoricul: doar schimburile încheiate (`gata`,
//   cu text), în ordine, apoi întrebarea nouă. Un schimb oprit, eșuat sau indisponibil rămâne pe ecran, dar nu pleacă.
// - Un singur răspuns e în zbor; mesajele pentru un schimb care nu mai e în zbor se ignoră.
import type { MesajPanou } from "./chat-flux.ts";
import { textRegulaCurat } from "./rute.ts";

/** `pin`: serverul a cerut PIN-ul operatorului și fereastra lui e deschisă; întrebarea încă n-a plecat spre agent. */
export type StareRaspuns = "pin" | "asteapta" | "scrie" | "gata" | "oprit" | "esuat" | "indisponibil";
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
  /** De ce nu a ajuns întrebarea la agent (textul rutei), pentru un schimb eșuat; altfel `null`. */
  motiv: string | null;
};

export type Conversatie = {
  schimburi: Schimb[];
  inZbor: number | null;
  urmator: number;
  /** Întrebarea la care omul a renunțat în fereastra PIN-ului, de pus înapoi în câmp; `nr` crește la fiecare renunțare. */
  inapoi: { text: string; nr: number } | null;
};

/** Un mesaj al conversației, în cuvintele panoului (ruta îl scrie în cuvintele contractului). */
export type MesajConversatie = { rol: "om" | "agent"; text: string };

export type EvChat =
  | { fel: "trimite"; text: string }
  | { fel: "reincearca" }
  | { fel: "flux"; id: number; mesaj: MesajPanou }
  /** Legătura a căzut, ruta a răspuns cu o eroare (`text`: de ce nu a ajuns întrebarea) sau fluxul s-a terminat fără `done`. */
  | { fel: "rupt"; id: number; text?: string }
  /** Ruta a răspuns 503: agentul nu este disponibil. */
  | { fel: "indisponibil"; id: number }
  | { fel: "opreste" }
  | { fel: "noua" }
  /** Ruta a cerut PIN-ul: fereastra lui e deschisă. */
  | { fel: "cere_pin"; id: number }
  /** PIN-ul a fost primit, întrebarea pleacă. */
  | { fel: "pin_dat"; id: number }
  /** Omul a renunțat în fereastra PIN-ului: întrebarea nu a plecat. */
  | { fel: "anulat"; id: number }
  | { fel: "regula"; id: number; pas: "salveaza" | "salvata" | "renunta" | "inapoi" }
  | { fel: "regula_eroare"; id: number; text: string };

/** Din contract (`ChatRequest`, `ChatMessage`). */
export const LIMITA_MESAJE = 40;
export const LIMITA_TEXT = 4000;
/** Cât text dintr-un răspuns se arată; peste, răspunsul se oprește ca eșuat. */
export const LIMITA_RASPUNS = 20_000;

export const CONVERSATIE_GOALA: Conversatie = { schimburi: [], inZbor: null, urmator: 1, inapoi: null };

const incheiat = (s: Schimb) => s.stare === "gata" && s.raspuns !== "";

/**
 * Un răspuns al agentului, cum pleacă în istoric: contractul primește cel mult 4000 de caractere pe mesaj, iar un răspuns
 * poate fi mai lung (pe ecran rămâne întreg). Peste, pleacă începutul lui, tăiat la ultimul spațiu de până la al 4000-lea
 * caracter (fără spațiu, după 3999), urmat de „…”. O pereche surogat (un emoji) nu se rupe.
 */
export function pentruIstoric(text: string): string {
  if (text.length <= LIMITA_TEXT) return text;
  let capat = -1;
  for (let i = LIMITA_TEXT - 1; i > 0; i--)
    if (/\s/.test(text[i])) {
      capat = i;
      break;
    }
  let inceput = text.slice(0, capat > 0 ? capat : LIMITA_TEXT - 1).trimEnd();
  if (/[\uD800-\uDBFF]$/.test(inceput)) inceput = inceput.slice(0, -1);
  return `${inceput}…`;
}

/** Istoricul de trimis înaintea unei întrebări: schimburile încheiate dintre primele `n`. */
const istoric = (schimburi: Schimb[]): MesajConversatie[] =>
  schimburi.filter(incheiat).flatMap((s) => [
    { rol: "om" as const, text: s.intrebare },
    { rol: "agent" as const, text: pentruIstoric(s.raspuns) },
  ]);

/** Răspunsul a trecut de `LIMITA_RASPUNS`: s-a tăiat, nu s-a rupt. */
const TEXT_PREA_LUNG = "Răspunsul e prea lung; se arată primele 20.000 de caractere.";

/**
 * Textul unui schimb eșuat: tăiat la limită, „s-a oprit înainte de final” doar dacă a sosit ceva din răspuns; altfel de ce nu a ajuns
 * întrebarea (textul rutei) sau, când a ajuns dar agentul nu a scris nimic, că nu a putut răspunde.
 */
export const textEsuat = (s: Schimb) =>
  s.motiv === TEXT_PREA_LUNG
    ? TEXT_PREA_LUNG
    : s.raspuns !== ""
      ? "Răspunsul s-a oprit înainte de final."
      : (s.motiv ?? "Agentul nu a putut răspunde.");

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

const nou = (id: number, intrebare: string): Schimb => ({ id, intrebare, raspuns: "", stare: "asteapta", regula: null, decizii: [], motiv: null });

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
        ? incheie(c, id, (s) => ({ ...s, raspuns: raspuns.slice(0, LIMITA_RASPUNS), stare: "esuat", motiv: TEXT_PREA_LUNG }))
        : inSchimb(c, id, (s) => ({ ...s, raspuns, stare: "scrie" }));
    }
    case "propunere": {
      // Prima propunere a răspunsului rămâne; una venită după ea (chiar după clicul pe „Salvează”) se ignoră, la fel
      // una goală după curățare (ruta nu o trimite). Se păstrează textul curățat: acela se arată și se salvează.
      const text = textRegulaCurat(m.text);
      return text ? inSchimb(c, id, (s) => (s.regula ? null : { ...s, regula: { text, stare: { fel: "propusa" } } })) : c;
    }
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
function pasRegula(s: Schimb, pas: "salveaza" | "salvata" | "renunta" | "inapoi" | { eroare: string }): Schimb | null {
  if (!s.regula) return null;
  const acum = s.regula.stare.fel;
  const liber = acum === "propusa" || acum === "eroare";
  let stare: StareRegulaPropusa;
  if (pas === "salveaza" && liber) stare = { fel: "se_salveaza" };
  else if (pas === "renunta" && liber) stare = { fel: "renuntat" };
  else if (pas === "salvata" && acum === "se_salveaza") stare = { fel: "salvata" };
  // Renunțarea la PIN: regula rămâne propusă, cu butoanele ei.
  else if (pas === "inapoi" && acum === "se_salveaza") stare = { fel: "propusa" };
  else if (typeof pas === "object" && acum === "se_salveaza") stare = { fel: "eroare", text: pas.eroare };
  else return null;
  return { ...s, regula: { ...s.regula, stare } };
}

export function pasChat(c: Conversatie, ev: EvChat): Conversatie {
  switch (ev.fel) {
    case "trimite": {
      const text = ev.text.trim();
      if (c.inZbor !== null || text === "" || text.length > LIMITA_TEXT || laLimita(c)) return c;
      return { ...c, schimburi: [...c.schimburi, nou(c.urmator, text)], inZbor: c.urmator, urmator: c.urmator + 1 };
    }
    case "reincearca": {
      const ultimul = c.schimburi.at(-1);
      if (!ultimul || !poateReincerca(c, ultimul.id) || preaMulte(c.schimburi.slice(0, -1))) return c;
      return { ...c, schimburi: [...c.schimburi.slice(0, -1), nou(c.urmator, ultimul.intrebare)], inZbor: c.urmator, urmator: c.urmator + 1 };
    }
    case "flux":
      return dinFlux(c, ev.id, ev.mesaj);
    case "rupt":
      return incheie(c, ev.id, (s) => ({ ...s, stare: "esuat", motiv: ev.text ?? null }));
    case "indisponibil":
      return incheie(c, ev.id, (s) => ({ ...s, stare: "indisponibil" }));
    case "opreste":
      return c.inZbor === null ? c : incheie(c, c.inZbor, (s) => ({ ...s, stare: "oprit" }));
    case "cere_pin":
      return c.inZbor !== ev.id ? c : inSchimb(c, ev.id, (s) => (s.stare === "asteapta" ? { ...s, stare: "pin" } : null));
    case "pin_dat":
      return c.inZbor !== ev.id ? c : inSchimb(c, ev.id, (s) => (s.stare === "pin" ? { ...s, stare: "asteapta" } : null));
    case "anulat": {
      const s = c.inZbor === ev.id ? c.schimburi.find((x) => x.id === ev.id) : undefined;
      if (!s) return c;
      return { ...c, schimburi: c.schimburi.filter((x) => x.id !== ev.id), inZbor: null, inapoi: { text: s.intrebare, nr: (c.inapoi?.nr ?? 0) + 1 } };
    }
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
