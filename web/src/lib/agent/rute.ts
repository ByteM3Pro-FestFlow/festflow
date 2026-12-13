// Ce au în comun rutele secțiunii „Agent” (`web/src/app/api/server/agent/`) și magazinul din browser: forma
// răspunsurilor, verificarea id-urilor și textele de eroare. Pur, fără secrete și fără apeluri; rutele fac apelurile.
import type { Decizie, ModAgent, Regula, StareAgent } from "./tipuri";

/** Cum a răspuns serverul API, din punctul de vedere al unei rute: un status HTTP, timpul depășit sau nicio legătură. */
export type Iesire = { fel: "raspuns"; status: number } | { fel: "timp" } | { fel: "retea" } | { fel: "forma" };

export type CodEroare =
  | "origine" | "oprit" | "pin" | "prea_mare" | "id" | "corp" | "nu_mai_merge" | "negasit" | "invalid" | "acces" | "timp" | "retea" | "server" | "forma"
  /** Nu vine de la o rută: omul a renunțat la comandă în fereastra PIN-ului. */
  | "anulat"
  /** Chatul: agentul nu este disponibil (503 de la server). */
  | "indisponibil"
  /** Chatul: sunt deja prea multe conversații deschise în panou (429). */
  | "ocupat"
  /** O regulă nouă: sunt deja 20 (409 de la server). */
  | "limita_reguli";
export type Eroare = { ok: false; cod: CodEroare; text: string; decizie?: Decizie };
export type RaspunsDecizie = { ok: true; decizie: Decizie } | Eroare;
export type RaspunsMod = { ok: true; mod: ModAgent; stare: StareAgent } | Eroare;
export type RaspunsRegula = { ok: true } | Eroare;
export type RaspunsDecizii = { ok: true; decizii: Decizie[]; revizie: number; necitite: string[] } | Eroare;
export type RaspunsRegulaNoua = { ok: true; regula: Regula } | Eroare;

/** Comenzile pe o decizie: calea din panou și calea din contract. */
export const COMENZI = { accepta: "accept", respinge: "reject", anuleaza: "undo" } as const;
export type ComandaDecizie = keyof typeof COMENZI;

/**
 * Id-urile deciziilor și ale regulilor sunt UUID-uri (`Uuid` din contract). Verificarea vine înaintea oricărei căi spre
 * server: fără bară, fără puncte, cu lungime fixă, deci ruta nu poate ajunge la altă cale a API-ului.
 */
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
export const idValid = (id: unknown): id is string => typeof id === "string" && UUID.test(id);

const MODURI: readonly ModAgent[] = ["oprit", "supravegheat", "autonom"];

/** Cât poate avea corpul cererii de schimbare a modului; `{"mod":"supravegheat"}` are 21 de caractere. */
export const MAX_CORP_MOD = 200;

/** Corpul cererii de schimbare a modului: `{ "mod": "oprit" | "supravegheat" | "autonom" }`, nimic altceva. */
export function modDinCorp(corp: string): ModAgent | null {
  if (corp.length > MAX_CORP_MOD) return null;
  try {
    const x: unknown = JSON.parse(corp);
    if (typeof x !== "object" || x === null || Array.isArray(x) || Object.keys(x).length !== 1) return null;
    const mod = (x as { mod?: unknown }).mod;
    return MODURI.find((m) => m === mod) ?? null;
  } catch {
    return null;
  }
}

/** `?dupa=N` din cererea de schimbări ale deciziilor: un întreg nenegativ, altfel `null`. */
export function revizieDinCerere(valoare: string | null): number | null {
  if (valoare === null || !/^\d{1,15}$/.test(valoare)) return null;
  return Number(valoare);
}

/**
 * Cât poate avea corpul unei cereri de chat, în octeți; cererea mai mare se refuză înainte de a fi citită. Încape orice
 * conversație permisă de contract: 40 de mesaje × 4000 de caractere, fiecare scris în JSON în cel mult 6 octeți
 * (`\u0001`), plus restul JSON-ului.
 */
export const LIMITA_CORP_CHAT = 1024 * 1024;
const LIMITA_MESAJE = 40;
const LIMITA_TEXT = 4000;
const LIMITA_REGULA = 280;
const ROL_SPRE_API = { om: "user", agent: "assistant" } as const;

const obiectCu = (x: unknown, chei: string[]): x is Record<string, unknown> =>
  typeof x === "object" && x !== null && !Array.isArray(x) && Object.keys(x).length === chei.length && chei.every((k) => k in x);

function jsonSigur(corp: string): unknown {
  try {
    return JSON.parse(corp);
  } catch {
    return undefined;
  }
}

/**
 * Corpul cererii de chat, în cuvintele panoului: `{ "mesaje": [{ "rol": "om" | "agent", "text": "…" }] }`, 1..40 mesaje,
 * fiecare text de 1..4000 de caractere (lungimea șirului, ca în contract), ultimul al omului; o întrebare a omului doar
 * din spații se refuză. Întoarce mesajele în
 * cuvintele contractului (`ChatMessage`), sau `null` pentru orice altă formă.
 */
export function chatDinCorp(corp: string): { role: "user" | "assistant"; text: string }[] | null {
  if (corp.length > LIMITA_CORP_CHAT) return null;
  const x = jsonSigur(corp);
  if (!obiectCu(x, ["mesaje"]) || !Array.isArray(x.mesaje)) return null;
  const mesaje: unknown[] = x.mesaje;
  if (mesaje.length < 1 || mesaje.length > LIMITA_MESAJE) return null;
  const bune = mesaje.every(
    (m) =>
      obiectCu(m, ["rol", "text"]) &&
      (m.rol === "om" || m.rol === "agent") &&
      typeof m.text === "string" &&
      m.text.length <= LIMITA_TEXT &&
      // O întrebare doar din spații nu pleacă; textul trimis rămâne cel scris.
      (m.rol === "agent" ? m.text.length >= 1 : m.text.trim().length >= 1),
  );
  if (!bune) return null;
  const toate = mesaje as { rol: "om" | "agent"; text: string }[];
  if (toate.at(-1)!.rol !== "om") return null;
  return toate.map((m) => ({ role: ROL_SPRE_API[m.rol], text: m.text }));
}

/** Caracterele de control (Cc). Cele care sunt spații (tab, rând nou) devin un spațiu, ca două cuvinte să nu se lipească. */
const CONTROL = /\p{Cc}/gu;
/**
 * Caracterele de format (Cf: lățime zero, direcția textului ca U+202E, cratima moale, etichetele U+E0000…) și surogatele
 * singure (Cs). Nu se văd sau schimbă felul în care se arată restul textului, deci o regulă ar putea arăta altfel decât
 * e salvată.
 */
const FORMAT = /[\p{Cf}\p{Cs}]/gu;
/** Spațiile, plus caracterele care se văd ca spațiu gol: umplutura Hangul (U+3164, U+115F, U+1160) și Braille gol (U+2800). */
const SPATII = /[\s\u3164\u2800\u115F\u1160]+/gu;
/** O regulă are cel puțin o literă sau o cifră. */
const LITERA_SAU_CIFRA = /[\p{L}\p{N}]/u;

/**
 * Textul folosibil al unei reguli, același pentru regula salvată de om, pentru propunerea din chat și pentru lista de
 * reguli de la API: fără caracterele de control, de format și surogatele singure, cu fiecare șir de spații făcut unul,
 * fără spațiile de la capete; apoi cel puțin o literă sau o cifră și 1..280 de caractere. Textul curățat este cel care
 * pleacă spre API, se arată și se păstrează. `null`: nu e o regulă.
 */
export function textRegulaCurat(x: unknown): string | null {
  if (typeof x !== "string") return null;
  const text = x
    .replace(CONTROL, (c) => (/\s/u.test(c) ? " " : ""))
    .replace(FORMAT, "")
    .replace(SPATII, " ")
    .trim();
  return text.length >= 1 && text.length <= LIMITA_REGULA && LITERA_SAU_CIFRA.test(text) ? text : null;
}

/** Corpul unei reguli noi: `{ "text": "…" }`; textul curățat (`textRegulaCurat`). */
export function regulaDinCorp(corp: string): string | null {
  if (corp.length > 2048) return null;
  const x = jsonSigur(corp);
  if (!obiectCu(x, ["text"])) return null;
  return textRegulaCurat(x.text);
}

export const TEXTE: Record<Exclude<CodEroare, "nu_mai_merge" | "negasit">, string> = {
  origine: "Cererea nu vine din panou.",
  oprit: "Secțiunea Agent este oprită pe acest server.",
  pin: "PIN greșit.",
  prea_mare: "Cererea este prea mare.",
  anulat: "Comanda nu a fost trimisă.",
  id: "Id-ul nu este valid.",
  corp: "Cererea nu are forma așteptată.",
  invalid: "Serverul a refuzat cererea: nu are forma așteptată.",
  acces: "Serverul a refuzat accesul panoului. Comanda nu s-a aplicat.",
  timp: "Serverul nu a răspuns la timp. Încearcă din nou.",
  retea: "Serverul nu răspunde. Încearcă din nou.",
  server: "Serverul a răspuns cu o eroare. Încearcă din nou.",
  forma: "Serverul a răspuns, dar panoul nu înțelege răspunsul.",
  indisponibil: "Agentul nu este disponibil acum, deci nu poate răspunde.",
  ocupat: "Sunt prea multe conversații deschise acum. Încearcă din nou peste puțin.",
  limita_reguli: "Sunt deja 20 de reguli. Șterge una ca să o poți salva pe aceasta.",
};

/**
 * Paza unei scrieri, în ordine: cererea vine din paginile panoului (403; un POST cu corp trebuie să fie
 * `application/json`, ca un formular din altă pagină să nu poată trimite fără întrebarea CORS a browserului), secțiunea
 * e pornită (404), PIN-ul operatorului e bun (401), iar corpul, când ruta îl citește, are `Content-Length` și nu trece
 * de limită (413). Toate înainte de a citi corpul și de orice apel spre server.
 */
export function verificaScriere(p: {
  altaParte: boolean;
  cuJson: boolean;
  contentType: string | null;
  pornit: boolean;
  pinBun: boolean;
  lungime?: { valoare: string | null; max: number };
}): { status: number; cod: CodEroare } | null {
  if (p.altaParte || (p.cuJson && !p.contentType?.startsWith("application/json"))) return { status: 403, cod: "origine" };
  if (!p.pornit) return { status: 404, cod: "oprit" };
  if (!p.pinBun) return { status: 401, cod: "pin" };
  if (p.lungime) {
    const v = p.lungime.valoare;
    if (v === null || !/^\d{1,9}$/.test(v) || Number(v) > p.lungime.max) return { status: 413, cod: "prea_mare" };
  }
  return null;
}

/** Ce înseamnă 409 („nu se mai poate”) și 404 pentru fiecare comandă, după contract. */
const PE_COMANDA: Record<ComandaDecizie | "mod" | "regula" | "regula_noua", { nu_mai_merge: string; negasit: string }> = {
  accepta: { nu_mai_merge: "Decizia nu mai așteaptă acceptul: a fost respinsă sau a expirat.", negasit: "Decizia nu mai există pe server." },
  respinge: {
    nu_mai_merge: "Decizia nu mai poate fi respinsă: a fost acceptată, s-a aplicat singură sau a expirat.",
    negasit: "Decizia nu mai există pe server.",
  },
  anuleaza: { nu_mai_merge: "Decizia nu mai are nicio acțiune care se poate anula.", negasit: "Decizia nu mai există pe server." },
  mod: { nu_mai_merge: "Modul nu se poate schimba acum.", negasit: "Serverul nu are agentul de operațiuni." },
  regula: { nu_mai_merge: "Regula nu se poate șterge acum.", negasit: "Regula nu mai există." },
  regula_noua: { nu_mai_merge: TEXTE.limita_reguli, negasit: "Serverul nu are încă regulile agentului." },
};

export type Comanda = keyof typeof PE_COMANDA;

/**
 * Eroarea de arătat omului și statusul HTTP al rutei. Textul este al panoului, niciodată corpul răspunsului de pe
 * server: un 401 sau un 403 nu spune nimic despre token, iar orice altă eroare a serverului devine un text fix.
 */
export function eroare(comanda: Comanda, iesire: Iesire): { status: number; corp: Eroare } {
  const e = (status: number, cod: CodEroare, text: string) => ({ status, corp: { ok: false as const, cod, text } });
  if (iesire.fel === "timp") return e(504, "timp", TEXTE.timp);
  if (iesire.fel === "retea") return e(502, "retea", TEXTE.retea);
  if (iesire.fel === "forma") return e(502, "forma", TEXTE.forma);
  switch (iesire.status) {
    case 409:
      return comanda === "regula_noua" ? e(409, "limita_reguli", TEXTE.limita_reguli) : e(409, "nu_mai_merge", PE_COMANDA[comanda].nu_mai_merge);
    case 404:
      return e(404, "negasit", PE_COMANDA[comanda].negasit);
    case 422:
      return e(422, "invalid", TEXTE.invalid);
    case 401:
    case 403:
      return e(502, "acces", TEXTE.acces);
    default:
      return e(502, "server", TEXTE.server);
  }
}

/** Textele chatului când întrebarea nu a ajuns la agent: nu e o comandă, deci nu „nu s-a aplicat”. */
export const TEXTE_CHAT = {
  negasit: "Serverul nu are încă chatul agentului.",
  acces: "Serverul a refuzat accesul panoului. Întrebarea nu a ajuns la agent.",
  nu_raspunde: "Serverul nu răspunde. Întrebarea nu a ajuns la agent.",
} as const;

/** Eroarea rutei de chat când cererea spre API nu a mers (503 și 422 le tratează ruta). */
export function eroareChat(iesire: Iesire): { status: number; corp: Eroare } {
  const e = (status: number, cod: CodEroare, text: string) => ({ status, corp: { ok: false as const, cod, text } });
  if (iesire.fel === "timp") return e(504, "timp", TEXTE_CHAT.nu_raspunde);
  if (iesire.fel === "retea") return e(502, "retea", TEXTE_CHAT.nu_raspunde);
  if (iesire.fel === "forma") return e(502, "forma", TEXTE_CHAT.nu_raspunde);
  if (iesire.status === 404) return e(404, "negasit", TEXTE_CHAT.negasit);
  if (iesire.status === 401 || iesire.status === 403) return e(502, "acces", TEXTE_CHAT.acces);
  return e(502, "server", TEXTE_CHAT.nu_raspunde);
}

/** De ce lipsește o parte a paginii, pentru rândul „fără date”. 404 înseamnă că serverul nu are încă endpoint-ul. */
export function textParte(iesire: Iesire): string {
  if (iesire.fel === "timp") return "serverul nu a răspuns la timp";
  if (iesire.fel === "retea") return "serverul nu răspunde";
  if (iesire.fel === "forma") return "serverul a trimis date pe care panoul nu le înțelege";
  if (iesire.status === 404) return "serverul nu are încă aceste date";
  if (iesire.status === 401 || iesire.status === 403) return "serverul a refuzat accesul panoului";
  return "serverul a răspuns cu o eroare";
}

/** Textul pentru un agent pe care serverul nu îl are (endpoint-urile lipsesc, ca pe serverul de azi) sau nu îl dă. */
export const textAgentLipsa = (iesire: Iesire): string =>
  iesire.fel === "raspuns" && iesire.status === 404 ? "serverul nu are încă agentul de operațiuni." : `${textParte(iesire)}.`;
