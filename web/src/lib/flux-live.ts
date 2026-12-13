// Cititorul fluxului live al API-ului (contracts/openapi.yaml, `streamLive`), prin ruta /api/server/live. Îl folosesc
// harta live (`live.ts`) și secțiunea „Agent” (`agent/transport.ts`), fiecare cu mesajele care o privesc.

/** Pozițiile vin la fiecare secundă, deci o tăcere atât de lungă înseamnă că legătura a căzut. */
const TACERE_MS = 8_000;

/**
 * Citește fluxul până se închide, cade sau tace prea mult. `trimite` primește doar mesajele cu numele din `nume`, cu
 * momentul sosirii (`performance.now()`); `deschis` se cheamă o dată, când serverul a răspuns cu fluxul.
 */
export async function citesteFlux(
  semnal: AbortSignal,
  nume: ReadonlySet<string>,
  trimite: (nume: string, date: unknown, laMs: number) => void,
  deschis?: () => void,
) {
  const inchide = new AbortController();
  const opreste = () => inchide.abort();
  semnal.addEventListener("abort", opreste);
  let garda = setTimeout(opreste, TACERE_MS);
  try {
    const raspuns = await fetch("/api/server/live", { signal: inchide.signal });
    if (!raspuns.ok || !raspuns.body) throw new Error(`HTTP ${raspuns.status}`);
    deschis?.();
    const cititor = raspuns.body.pipeThrough(new TextDecoderStream()).getReader();
    let rest = "";
    for (;;) {
      const { done, value } = await cititor.read();
      if (done) return;
      clearTimeout(garda);
      garda = setTimeout(opreste, TACERE_MS);
      const mesaje = (rest + value).split("\n\n");
      rest = mesaje.pop()!;
      for (const text of mesaje) {
        const n = /^event: (.*)$/m.exec(text)?.[1];
        const date = /^data: (.*)$/m.exec(text)?.[1];
        if (!n || !date || !nume.has(n)) continue;
        let obiect: unknown;
        try {
          obiect = JSON.parse(date);
        } catch {
          // Un mesaj stricat se sare; fluxul merge mai departe.
          continue;
        }
        trimite(n, obiect, performance.now());
      }
    }
  } finally {
    clearTimeout(garda);
    semnal.removeEventListener("abort", opreste);
  }
}
