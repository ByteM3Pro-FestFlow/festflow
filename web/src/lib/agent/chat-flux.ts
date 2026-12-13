// Fluxul chatului cu agentul (contracts/openapi.yaml, `chatWithAgent`), citit și rescris. Pur, fără rețea.
//
// - Pe serverul Next.js, `traducator()` citește fluxul API-ului și scrie altul, al panoului: doar mesajele pe care
//   panoul le înțelege și doar câmpurile lor, deci nimic altceva de la backend (mesajul unei erori, câmpuri noi) nu
//   ajunge în browser. Un flux care se termină fără `done` sau `error`, un `done` stricat sau prea mult text devin o
//   eroare, iar fluxul se închide.
// - În browser, același cititor citește fluxul panoului, iar `dinPanou` îl înțelege.
import { idValid } from "./rute.ts";

/**
 * Un mesaj SSE citit: un semn de viață (o linie care începe cu `:`), un mesaj cu nume și date, sau `prea_lung`: o linie
 * sau un mesaj a trecut de `LIMITA_LINIE_OCTETI`; după el cititorul nu mai întoarce nimic.
 */
export type MesajSse = { fel: "viata" } | { fel: "mesaj"; nume: string; date: string } | { fel: "prea_lung" };

/**
 * Cât poate avea o linie neterminată sau un mesaj nesfârșit (fără rândul gol), în octeți UTF-8. Fiecare linie `data:`
 * a mesajului numără octeții ei plus 1 (`\n`-ul care le unește), deci și liniile goale se numără.
 */
export const LIMITA_LINIE_OCTETI = 128 * 1024;
/** Câte linii `data:` poate avea un mesaj. */
export const LIMITA_LINII_DATA = 1024;

/** Octeții UTF-8 ai unui text, fără să-l codeze. */
function octetiUtf8(t: string): number {
  let n = 0;
  for (let i = 0; i < t.length; i++) {
    const c = t.charCodeAt(i);
    // Un surogat numără 2: perechea (o literă de 4 octeți) face 4.
    n += c < 0x80 ? 1 : c < 0x800 || (c >= 0xd800 && c <= 0xdfff) ? 2 : 3;
  }
  return n;
}

const SFARSIT_LINIE = /\r\n|\r|\n/g;

/**
 * Cititorul SSE, după regulile formatului: liniile se termină cu LF, CRLF sau CR; un rând gol trimite mesajul; mai
 * multe linii `data:` se unesc cu `\n`; un singur spațiu după `:` se scoate. Octeții vin în bucăți oarecare, deci
 * literele din mai mulți octeți (ă, ț, „”) și liniile tăiate între bucăți se recompun. Sfârșitul de linie se caută doar
 * în bucata nouă, iar o linie sau un mesaj peste `LIMITA_LINIE_OCTETI` oprește cititorul (memorie și timp mărginite).
 */
export function cititorSse() {
  const decodor = new TextDecoder("utf-8");
  /** Bucățile liniei neterminate și octeții lor. */
  let rest: string[] = [];
  let octetiRest = 0;
  /** Bucata de dinainte s-a terminat cu `\r`: un `\n` la începutul următoarei ține de același sfârșit de linie. */
  let dupaCr = false;
  let nume = "";
  let date: string[] = [];
  let octetiMesaj = 0;
  let oprit = false;

  function opreste(iesire: MesajSse[]) {
    oprit = true;
    rest = [];
    date = [];
    iesire.push({ fel: "prea_lung" });
  }

  function linie(l: string, iesire: MesajSse[]) {
    if (l === "") {
      if (date.length > 0) iesire.push({ fel: "mesaj", nume: nume || "message", date: date.join("\n") });
      nume = "";
      date = [];
      octetiMesaj = 0;
      return;
    }
    if (l.startsWith(":")) {
      // Mai multe semne de viață la rând fac unul: un flux de comentarii nu umple nimic.
      if (iesire.at(-1)?.fel !== "viata") iesire.push({ fel: "viata" });
      return;
    }
    const i = l.indexOf(":");
    const camp = i < 0 ? l : l.slice(0, i);
    let valoare = i < 0 ? "" : l.slice(i + 1);
    if (valoare.startsWith(" ")) valoare = valoare.slice(1);
    if (camp === "event") nume = valoare;
    else if (camp === "data") {
      date.push(valoare);
      octetiMesaj += octetiUtf8(valoare) + 1;
      if (octetiMesaj > LIMITA_LINIE_OCTETI || date.length > LIMITA_LINII_DATA) opreste(iesire);
    }
  }

  function text(t: string): MesajSse[] {
    const iesire: MesajSse[] = [];
    if (oprit) return iesire;
    if (dupaCr && t.startsWith("\n")) t = t.slice(1);
    dupaCr = false;
    let de = 0;
    SFARSIT_LINIE.lastIndex = 0;
    for (let m = SFARSIT_LINIE.exec(t); m; m = SFARSIT_LINIE.exec(t)) {
      // Un `\r` la capătul bucății poate fi urmat de `\n` în bucata următoare.
      if (m[0] === "\r" && m.index === t.length - 1) dupaCr = true;
      // Un comentariu întreg din bucata aceasta nu se copiază: contează doar că e un semn de viață (un potop de
      // comentarii nu lasă în urmă câte un șir pentru fiecare linie).
      const bucata = rest.length === 0 && t.charCodeAt(de) === 58 ? ":" : t.slice(de, m.index);
      const l = rest.length > 0 ? rest.join("") + bucata : bucata;
      rest = [];
      octetiRest = 0;
      linie(l, iesire);
      if (oprit) return iesire;
      de = SFARSIT_LINIE.lastIndex;
    }
    if (de < t.length) {
      const r = t.slice(de);
      rest.push(r);
      octetiRest += octetiUtf8(r);
      if (octetiRest > LIMITA_LINIE_OCTETI) opreste(iesire);
    }
    return iesire;
  }

  return {
    citeste: (bucata: Uint8Array): MesajSse[] => text(decodor.decode(bucata, { stream: true })),
    /** Sfârșitul fluxului: ce a rămas în decodor; un mesaj fără rândul gol de la capăt se aruncă. */
    termina: (): MesajSse[] => text(decodor.decode()),
  };
}

/** Ce înțelege panoul din fluxul chatului. */
export type MesajPanou =
  | { fel: "delta"; text: string }
  | { fel: "propunere"; text: string }
  | { fel: "gata"; decizii: string[] }
  | { fel: "eroare"; cod: "indisponibil" | "eroare" };

/** Cât text pot aduce mesajele `delta` dintr-un răspuns, în octeți UTF-8; peste, răspunsul se oprește cu eroare. */
export const LIMITA_DELTA_OCTETI = 64 * 1024;
/** Lungimea maximă a unei reguli, din contract (`ChatPolicyProposal`, `PolicyCreate`). */
export const LIMITA_REGULA = 280;
/** Semnul de viață trimis spre browser, ca tunelul să nu închidă legătura. */
export const VIATA = ": \n\n";

const EROARE: MesajPanou = { fel: "eroare", cod: "eroare" };

function obiectJson(date: string): Record<string, unknown> | null {
  try {
    const x: unknown = JSON.parse(date);
    return typeof x === "object" && x !== null && !Array.isArray(x) ? (x as Record<string, unknown>) : null;
  } catch {
    return null;
  }
}

const textRegula = (x: unknown): x is string => typeof x === "string" && x.length >= 1 && x.length <= LIMITA_REGULA;

/**
 * Un mesaj din fluxul API-ului, în cuvintele panoului. `null`: se aruncă (nume necunoscut, o bucată de text stricată).
 * Un `done` stricat este o eroare: răspunsul nu se poate încheia corect.
 */
export function dinApi({ nume, date }: { nume: string; date: string }): MesajPanou | null {
  const x = obiectJson(date);
  switch (nume) {
    case "delta":
      return x && typeof x.text === "string" && x.text !== "" ? { fel: "delta", text: x.text } : null;
    case "policy_proposal":
      return x && textRegula(x.text) ? { fel: "propunere", text: x.text } : null;
    case "done":
      return x && Array.isArray(x.decision_ids) ? { fel: "gata", decizii: x.decision_ids.filter(idValid) } : EROARE;
    case "error":
      return { fel: "eroare", cod: x?.code === "agent_unavailable" ? "indisponibil" : "eroare" };
    default:
      return null;
  }
}

/** Un mesaj al panoului, scris ca SSE: numele de eveniment al contractului, datele în cuvintele panoului. */
export function textSse(m: MesajPanou): string {
  const [nume, date] =
    m.fel === "delta"
      ? ["delta", { text: m.text }]
      : m.fel === "propunere"
        ? ["policy_proposal", { text: m.text }]
        : m.fel === "gata"
          ? ["done", { decizii: m.decizii }]
          : ["error", { cod: m.cod }];
  return `event: ${nume}\ndata: ${JSON.stringify(date)}\n\n`;
}

/** Un mesaj din fluxul panoului, citit în browser. Ce nu are exact forma panoului se aruncă. */
export function dinPanou({ nume, date }: { nume: string; date: string }): MesajPanou | null {
  const x = obiectJson(date);
  if (!x) return null;
  switch (nume) {
    case "delta":
      return typeof x.text === "string" ? { fel: "delta", text: x.text } : null;
    case "policy_proposal":
      return textRegula(x.text) ? { fel: "propunere", text: x.text } : null;
    case "done":
      return Array.isArray(x.decizii) && x.decizii.every(idValid) ? { fel: "gata", decizii: x.decizii } : null;
    case "error":
      return x.cod === "indisponibil" || x.cod === "eroare" ? { fel: "eroare", cod: x.cod } : null;
    default:
      return null;
  }
}

/**
 * Traducătorul de pe server: octeții fluxului API-ului intră, textul fluxului panoului iese. `gata` spune că fluxul
 * panoului s-a încheiat (după `done` sau `error`) și că ruta poate închide; după aceea nu mai iese nimic.
 */
export function traducator() {
  const cititor = cititorSse();
  const codor = new TextEncoder();
  let octetiDelta = 0;
  let inchis = false;
  /** Cel mult o propunere de regulă pe răspuns: prima; celelalte nu ies (nici nu înlocuiesc una salvată). */
  let propus = false;

  const inchide = (m: MesajPanou) => {
    inchis = true;
    return textSse(m);
  };

  function traduce(mesaje: MesajSse[]): string {
    let iesire = "";
    for (const x of mesaje) {
      if (inchis) break;
      // Semnele de viață ale API-ului nu trec mai departe (unul câte unul ar umple browserul): ruta trimite ale ei.
      if (x.fel === "viata") continue;
      if (x.fel === "prea_lung") {
        iesire += inchide(EROARE);
        break;
      }
      const m = dinApi(x);
      if (!m) continue;
      if (m.fel === "propunere") {
        if (propus) continue;
        propus = true;
      }
      if (m.fel === "delta") {
        octetiDelta += codor.encode(m.text).length;
        if (octetiDelta > LIMITA_DELTA_OCTETI) {
          iesire += inchide(EROARE);
          break;
        }
      }
      iesire += m.fel === "gata" || m.fel === "eroare" ? inchide(m) : textSse(m);
    }
    return iesire;
  }

  return {
    bucata(b: Uint8Array): { text: string; gata: boolean } {
      if (inchis) return { text: "", gata: true };
      const text = traduce(cititor.citeste(b));
      return { text, gata: inchis };
    },
    /** Fluxul API-ului s-a terminat: fără `done` sau `error` înainte, răspunsul s-a rupt. */
    sfarsit(): string {
      if (inchis) return "";
      const text = traduce(cititor.termina());
      return inchis ? text : text + inchide(EROARE);
    },
    /** API-ul a tăcut prea mult: răspunsul se oprește cu eroare. */
    inactiv: (): string => (inchis ? "" : inchide(EROARE)),
  };
}
