// Fluxul chatului cu agentul (contracts/openapi.yaml, `chatWithAgent`), citit și rescris. Pur, fără rețea.
//
// - Pe serverul Next.js, `traducator()` citește fluxul API-ului și scrie altul, al panoului: doar mesajele pe care
//   panoul le înțelege și doar câmpurile lor, deci nimic altceva de la backend (mesajul unei erori, câmpuri noi) nu
//   ajunge în browser. Un flux care se termină fără `done` sau `error`, un `done` stricat sau prea mult text devin o
//   eroare, iar fluxul se închide.
// - În browser, același cititor citește fluxul panoului, iar `dinPanou` îl înțelege.
import { idValid } from "./rute.ts";

/** Un mesaj SSE citit: un semn de viață (o linie care începe cu `:`) sau un mesaj cu nume și date. */
export type MesajSse = { fel: "viata" } | { fel: "mesaj"; nume: string; date: string };

/**
 * Cititorul SSE, după regulile formatului: liniile se termină cu LF, CRLF sau CR; un rând gol trimite mesajul; mai
 * multe linii `data:` se unesc cu `\n`; un singur spațiu după `:` se scoate. Octeții vin în bucăți oarecare, deci
 * literele din mai mulți octeți (ă, ț, „”) și liniile tăiate între bucăți se recompun.
 */
export function cititorSse() {
  const decodor = new TextDecoder("utf-8");
  let rest = "";
  /** Bucata de dinainte s-a terminat cu `\r`: un `\n` la începutul următoarei ține de același sfârșit de linie. */
  let dupaCr = false;
  let nume = "";
  let date: string[] = [];

  function linie(l: string, iesire: MesajSse[]) {
    if (l === "") {
      if (date.length > 0) iesire.push({ fel: "mesaj", nume: nume || "message", date: date.join("\n") });
      nume = "";
      date = [];
      return;
    }
    if (l.startsWith(":")) {
      iesire.push({ fel: "viata" });
      return;
    }
    const i = l.indexOf(":");
    const camp = i < 0 ? l : l.slice(0, i);
    let valoare = i < 0 ? "" : l.slice(i + 1);
    if (valoare.startsWith(" ")) valoare = valoare.slice(1);
    if (camp === "event") nume = valoare;
    else if (camp === "data") date.push(valoare);
  }

  function text(t: string): MesajSse[] {
    const iesire: MesajSse[] = [];
    if (dupaCr && t.startsWith("\n")) t = t.slice(1);
    dupaCr = false;
    rest += t;
    for (;;) {
      const m = /\r\n|\r|\n/.exec(rest);
      if (!m) break;
      // Un `\r` la capătul textului poate fi urmat de `\n` în bucata următoare.
      if (m[0] === "\r" && m.index === rest.length - 1) {
        dupaCr = true;
        linie(rest.slice(0, m.index), iesire);
        rest = "";
        break;
      }
      linie(rest.slice(0, m.index), iesire);
      rest = rest.slice(m.index + m[0].length);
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

  const inchide = (m: MesajPanou) => {
    inchis = true;
    return textSse(m);
  };

  function traduce(mesaje: MesajSse[]): string {
    let iesire = "";
    for (const x of mesaje) {
      if (inchis) break;
      if (x.fel === "viata") {
        iesire += VIATA;
        continue;
      }
      const m = dinApi(x);
      if (!m) continue;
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
