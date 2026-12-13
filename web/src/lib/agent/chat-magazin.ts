// Magazinul chatului „Întreabă agentul”: conversația (`chat.ts`) și cererea în zbor. Trăiește cât pagina: rămâne când
// sertarul se închide sau omul trece prin alte secțiuni (un răspuns în zbor merge mai departe), dispare la reîncărcare
// sau când omul părăsește pagina. Nu se scrie nicăieri (nici în localStorage).
//
// Rețeaua vine din afară (`TransportChat`), ca testele să o conducă; în browser este `transportChatBrowser`.
import { CONVERSATIE_GOALA, type EvChat, type MesajConversatie, deTrimis, pasChat } from "./chat.ts";
import { type MesajPanou, cititorSse, dinPanou } from "./chat-flux.ts";
import type { Raspuns } from "./tipuri";

/** Cum s-a încheiat o cerere: cu `done` sau `error` primit (`gata`), 503 (`indisponibil`) sau altfel (`rupt`). */
export type IesireChat = "gata" | "indisponibil" | "rupt";

export type TransportChat = {
  /** Trimite conversația și dă fiecare mesaj al fluxului lui `pe`. Aruncă la o legătură căzută sau oprită. */
  trimite(mesaje: MesajConversatie[], semnal: AbortSignal, pe: (m: MesajPanou) => void): Promise<IesireChat>;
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
      .trimite(mesaje, oprire.signal, (mesaj) => pas({ fel: "flux", id, mesaj }))
      .then(
        (iesire) => {
          if (iesire === "indisponibil") pas({ fel: "indisponibil", id });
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
      pas(r.ok ? { fel: "regula", id, pas: "salvata" } : { fel: "regula_eroare", id, text: r.mesaj });
    },
    /** Omul a părăsit pagina: ce e în zbor se oprește, conversația se uită. */
    paraseste() {
      zbor?.oprire.abort();
      zbor = null;
      if (c === CONVERSATIE_GOALA) return;
      c = { ...CONVERSATIE_GOALA, urmator: c.urmator };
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

/** Singurul apel al chatului spre ruta panoului (care adaugă tokenul pe server); aici se poate adăuga un antet comun. */
export const cereChat = (mesaje: MesajConversatie[], semnal: AbortSignal) =>
  fetch("/api/server/agent/chat", {
    method: "POST",
    cache: "no-store",
    signal: semnal,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ mesaje }),
  });

/** Rețeaua chatului în browser: cererea, apoi fluxul panoului citit mesaj cu mesaj. */
export const transportChatBrowser: TransportChat = {
  async trimite(mesaje, semnal, pe) {
    const r = await cereChat(mesaje, semnal);
    if (r.status === 503) {
      await r.body?.cancel().catch(() => {});
      return "indisponibil";
    }
    if (!r.ok || !r.body) {
      await r.body?.cancel().catch(() => {});
      return "rupt";
    }
    const cititor = cititorSse();
    const sursa = r.body.getReader();
    let incheiat = false;
    const da = (mesaje: ReturnType<typeof cititor.citeste>) => {
      for (const x of mesaje) {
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
      if (incheiat) {
        await sursa.cancel().catch(() => {});
        return "gata";
      }
    }
    da(cititor.termina());
    return incheiat ? "gata" : "rupt";
  },
};
