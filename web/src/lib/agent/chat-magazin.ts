// Magazinul chatului „Întreabă agentul”: conversația (`chat.ts`) și cererea în zbor. Trăiește cât pagina: rămâne când
// sertarul se închide sau omul trece prin alte secțiuni (un răspuns în zbor merge mai departe), dispare la reîncărcare
// sau când omul părăsește pagina. Nu se scrie nicăieri (nici în localStorage).
//
// Rețeaua vine din afară (`TransportChat`), ca testele să o conducă; în browser este `transportChatBrowser`.
import { CONVERSATIE_GOALA, type EvChat, type MesajConversatie, deTrimis, pasChat } from "./chat.ts";
import { type MesajPanou, cititorSse, dinPanou } from "./chat-flux.ts";
import { ANTET_PIN, cuPin } from "./pin.ts";
import { TEXTE_CHAT } from "./rute.ts";
import type { Raspuns } from "./tipuri";

/**
 * Cum s-a încheiat o cerere: cu `done` sau `error` primit (`gata`), 503 (`indisponibil`), omul a renunțat în fereastra
 * PIN-ului (`anulat`: nimic nu a plecat spre agent), cererea nu a ajuns la agent (`neajuns`, cu textul de arătat) sau
 * fluxul s-a rupt (`rupt`).
 */
export type IesireChat = "gata" | "indisponibil" | "anulat" | "rupt" | { neajuns: string };

export type TransportChat = {
  /**
   * Trimite conversația și dă fiecare mesaj al fluxului lui `pe`. `pin` spune când ruta a cerut PIN-ul (fereastra lui se
   * deschide) și când a trecut de el. Aruncă la o legătură căzută sau oprită.
   */
  trimite(mesaje: MesajConversatie[], semnal: AbortSignal, pe: (m: MesajPanou) => void, pin: (s: "cere" | "dat") => void): Promise<IesireChat>;
};

export function creeazaChat(transport: TransportChat, salveaza: (text: string) => Promise<Raspuns>) {
  let c = CONVERSATIE_GOALA;
  const ascultatori = new Set<() => void>();
  /** Cererea în zbor și schimbul ei. */
  let zbor: { id: number; oprire: AbortController } | null = null;

  function pas(ev: EvChat) {
    const n = pasChat(c, ev);
    if (n === c) return;
    c = n;
    // Schimbul nu mai e în zbor (gata, oprit, o conversație nouă): cererea lui se oprește.
    if (zbor && c.inZbor !== zbor.id) {
      zbor.oprire.abort();
      zbor = null;
    }
    for (const f of ascultatori) f();
  }

  function porneste() {
    const id = c.inZbor;
    const mesaje = deTrimis(c);
    if (id === null || !mesaje) return;
    const oprire = new AbortController();
    zbor = { id, oprire };
    transport
      .trimite(
        mesaje,
        oprire.signal,
        (mesaj) => pas({ fel: "flux", id, mesaj }),
        (s) => pas({ fel: s === "cere" ? "cere_pin" : "pin_dat", id }),
      )
      .then(
        (iesire) => {
          if (typeof iesire === "object") pas({ fel: "rupt", id, text: iesire.neajuns });
          else if (iesire === "indisponibil") pas({ fel: "indisponibil", id });
          else if (iesire === "anulat") pas({ fel: "anulat", id });
          else if (iesire === "rupt") pas({ fel: "rupt", id });
        },
        () => pas({ fel: "rupt", id }),
      );
  }

  /** Un pas care poate porni o cerere; `true` dacă a pornit-o. */
  function pleaca(ev: EvChat): boolean {
    const inainte = c;
    pas(ev);
    if (c === inainte || c.inZbor === null) return false;
    porneste();
    return true;
  }

  return {
    stare: () => c,
    abonare(f: () => void) {
      ascultatori.add(f);
      return () => void ascultatori.delete(f);
    },
    trimite: (text: string) => pleaca({ fel: "trimite", text }),
    reincearca: () => pleaca({ fel: "reincearca" }),
    opreste: () => pas({ fel: "opreste" }),
    noua: () => pas({ fel: "noua" }),
    renuntaRegula: (id: number) => pas({ fel: "regula", id, pas: "renunta" }),
    /** Salvează regula propusă a unui schimb; un al doilea clic cât se salvează nu trimite nimic. */
    async salveazaRegula(id: number) {
      const inainte = c;
      pas({ fel: "regula", id, pas: "salveaza" });
      if (c === inainte) return;
      const text = c.schimburi.find((s) => s.id === id)?.regula?.text ?? "";
      const r = await salveaza(text).catch((): Raspuns => ({ ok: false, mesaj: "Regula nu s-a salvat: serverul nu a răspuns." }));
      // Renunțarea în fereastra PIN-ului lasă regula propusă, fără mesaj.
      pas(r.ok ? { fel: "regula", id, pas: "salvata" } : r.anulat ? { fel: "regula", id, pas: "inapoi" } : { fel: "regula_eroare", id, text: r.mesaj });
    },
    /** Omul a părăsit pagina: ce e în zbor se oprește, conversația se uită. */
    paraseste() {
      zbor?.oprire.abort();
      zbor = null;
      if (c === CONVERSATIE_GOALA) return;
      // Numerele merg mai departe (id-urile schimburilor, renunțările la PIN), ca nimic vechi să nu nimerească ceva nou.
      c = { ...CONVERSATIE_GOALA, urmator: c.urmator, inapoi: c.inapoi };
      for (const f of ascultatori) f();
    },
  };
}

export type Chat = ReturnType<typeof creeazaChat>;

/** Chatul creat abia la prima folosire: cu secțiunea oprită nu se creează nimic și nu pleacă nicio cerere. */
export function chatLenes(fabrica: () => Chat): Chat {
  let ch: Chat | null = null;
  const ia = () => (ch ??= fabrica());
  return {
    stare: () => ch?.stare() ?? CONVERSATIE_GOALA,
    abonare: (f) => ia().abonare(f),
    trimite: (text) => ia().trimite(text),
    reincearca: () => ia().reincearca(),
    opreste: () => ch?.opreste(),
    noua: () => ch?.noua(),
    renuntaRegula: (id) => ch?.renuntaRegula(id),
    salveazaRegula: async (id) => ch?.salveazaRegula(id),
    paraseste: () => ch?.paraseste(),
  };
}

/**
 * Codul și textul unei erori a rutei panoului (`{ ok: false, cod, text }`, textul de 1..300 de caractere); altceva (o
 * pagină a tunelului) înseamnă că serverul nu răspunde.
 */
async function eroareRuta(r: Response): Promise<{ cod: string | null; text: string }> {
  const generic = { cod: null, text: TEXTE_CHAT.nu_raspunde };
  try {
    const x: unknown = await r.json();
    if (typeof x !== "object" || x === null || (x as { ok?: unknown }).ok !== false) return generic;
    const { cod, text } = x as { cod?: unknown; text?: unknown };
    if (typeof text !== "string" || text === "" || text.length > 300) return generic;
    return { cod: typeof cod === "string" ? cod : null, text };
  } catch {
    await r.body?.cancel().catch(() => {});
    return generic;
  }
}

/** Singurul apel al chatului spre ruta panoului (care adaugă tokenul pe server), cu PIN-ul operatorului. */
export const cereChat = (mesaje: MesajConversatie[], semnal: AbortSignal, pin: string) =>
  fetch("/api/server/agent/chat", {
    method: "POST",
    cache: "no-store",
    signal: semnal,
    headers: { "Content-Type": "application/json", [ANTET_PIN]: pin },
    body: JSON.stringify({ mesaje }),
  });

/**
 * Rețeaua chatului în browser: cererea, cu PIN-ul cerut de `cuPin` la 401 (fiecare întrebare costă apeluri la model),
 * apoi fluxul panoului citit mesaj cu mesaj. Întrebarea pleacă spre agent o singură dată, cu PIN-ul bun.
 */
export const transportChatBrowser: TransportChat = {
  async trimite(mesaje, semnal, pe, pin) {
    let r: Response | null;
    try {
      r = await cuPin(async (p) => {
        const x = await cereChat(mesaje, semnal, p);
        pin(x.status === 401 ? "cere" : "dat");
        return x;
      });
    } catch {
      // Rețeaua a căzut înainte de răspuns (sau omul a oprit cererea: atunci schimbul nu mai e în zbor).
      return { neajuns: TEXTE_CHAT.nu_raspunde };
    }
    if (r === null) return "anulat";
    if (!r.ok || !r.body) {
      // „Agentul nu este disponibil” doar când chiar ruta panoului spune asta (JSON cu `indisponibil`), nu o pagină a tunelului.
      const e = await eroareRuta(r);
      return e.cod === "indisponibil" ? "indisponibil" : { neajuns: e.text };
    }
    // Un 200 care nu e fluxul panoului (o pagină HTML a tunelului) nu e un răspuns al agentului.
    if (!(r.headers.get("content-type") ?? "").startsWith("text/event-stream")) {
      await r.body.cancel().catch(() => {});
      return { neajuns: TEXTE_CHAT.nu_raspunde };
    }
    const cititor = cititorSse();
    const sursa = r.body.getReader();
    let incheiat = false;
    let prea = false;
    const da = (mesaje: ReturnType<typeof cititor.citeste>) => {
      for (const x of mesaje) {
        if (x.fel === "prea_lung") prea = true;
        if (x.fel !== "mesaj") continue;
        const m = dinPanou(x);
        if (!m) continue;
        pe(m);
        if (m.fel === "gata" || m.fel === "eroare") incheiat = true;
      }
    };
    for (;;) {
      const { done, value } = await sursa.read();
      if (done) break;
      da(cititor.citeste(value));
      if (incheiat || prea) {
        await sursa.cancel().catch(() => {});
        return incheiat ? "gata" : "rupt";
      }
    }
    da(cititor.termina());
    return incheiat ? "gata" : "rupt";
  },
};
