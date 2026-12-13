// Citirea unui răspuns JSON de la API cu o limită de mărime, ca un câmp uriaș să nu umple memoria panoului.

/**
 * Cât poate avea un răspuns JSON al API-ului pentru rutele secțiunii „Agent”, în octeți decodați (după gzip). Cel mai
 * mare răspuns cinstit este o listă de 200 de decizii, mult sub limită.
 */
export const LIMITA_JSON_API = 2 * 1024 * 1024;

/**
 * Corpul răspunsului, citit ca JSON, cel mult `LIMITA_JSON_API` octeți. Peste limită citirea se oprește, corpul se
 * anulează, apelul se oprește prin `oprire` și nimic din corp nu se păstrează; JSON-ul stricat aruncă la fel. Cine
 * cheamă tratează orice aruncare ca un răspuns fără forma contractului (`forma`).
 */
export async function jsonMarginit(r: Response, oprire?: AbortController, limita = LIMITA_JSON_API): Promise<unknown> {
  if (!r.body) return JSON.parse("");
  const cititor = r.body.getReader();
  const decodor = new TextDecoder();
  let text = "";
  let octeti = 0;
  try {
    for (;;) {
      const { done, value } = await cititor.read();
      if (done) break;
      octeti += value.byteLength;
      if (octeti > limita) {
        text = "";
        oprire?.abort();
        throw new Error("răspuns prea mare");
      }
      text += decodor.decode(value, { stream: true });
    }
    return JSON.parse(text + decodor.decode());
  } finally {
    cititor.cancel().catch(() => {});
  }
}
