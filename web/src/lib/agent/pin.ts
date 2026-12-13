// PIN-ul operatorului pentru scrierile spre agent. Citirea rămâne deschisă oricui; acceptul, respingerea, anularea,
// modul și ștergerea unei reguli cer PIN-ul, același cu al camerei de control a simulatorului (`CONTROL_PIN`).
//
// Modulul nu știe nimic de deciziile agentului: îl folosesc transportul magazinului și sertarul de chat. PIN-ul stă în
// `sessionStorage["festflow-pin"]`, cheia pe care o folosesc și turul demo și camera de control, ca un PIN dat într-un
// loc să meargă în celelalte. Fereastra care îl cere se înregistrează aici (`inregistreazaIntrebarea`).

/** Antetul în care pleacă PIN-ul; serverul îl citește fără să țină cont de majuscule. */
export const ANTET_PIN = "X-Control-Pin";
export const CHEIE_PIN = "festflow-pin";

export type Stocare = { getItem(cheie: string): string | null; setItem(cheie: string, valoare: string): void };

/**
 * Fereastra care cere PIN-ul. `cere` întoarce PIN-ul dat sau `null` când omul renunță; `gresit` spune că PIN-ul trimis
 * a fost refuzat. Fereastra rămâne deschisă între încercări și se închide la `gata`.
 */
export type IntrebarePin = { cere(gresit: boolean): Promise<string | null>; gata(): void };

let intrebareaPaginii: IntrebarePin | null = null;

/** Fereastra paginii; întoarce dezabonarea. Ultima înregistrată răspunde. */
export function inregistreazaIntrebarea(i: IntrebarePin): () => void {
  intrebareaPaginii = i;
  return () => {
    if (intrebareaPaginii === i) intrebareaPaginii = null;
  };
}

/** `sessionStorage`, când există (în browser și dacă nu e blocat). */
function stocareaBrowserului(): Stocare | null {
  try {
    return typeof sessionStorage === "undefined" ? null : sessionStorage;
  } catch {
    return null;
  }
}

/** Un 401 al unei rute a panoului care spune că PIN-ul lipsește sau e greșit. Corpul rămâne de citit pentru cine a cerut. */
async function cerePin(r: Response): Promise<boolean> {
  if (r.status !== 401) return false;
  try {
    const corp: unknown = await r.clone().json();
    return typeof corp === "object" && corp !== null && (corp as { cod?: unknown }).cod === "pin";
  } catch {
    return false;
  }
}

/**
 * Trimite o scriere cu PIN-ul ținut minte. La 401 `pin` cere PIN-ul și repetă comanda o dată pentru fiecare PIN dat,
 * până trece sau omul renunță (`null`: comanda nu mai pleacă). Fără fereastră înregistrată, 401 ajunge la cine a cerut.
 */
export async function cuPin(
  trimite: (pin: string) => Promise<Response>,
  { stocare = stocareaBrowserului(), intrebare = intrebareaPaginii }: { stocare?: Stocare | null; intrebare?: IntrebarePin | null } = {},
): Promise<Response | null> {
  const citit = (() => {
    try {
      return stocare?.getItem(CHEIE_PIN) ?? "";
    } catch {
      return "";
    }
  })();
  let r = await trimite(citit);
  if (!intrebare || !(await cerePin(r))) return r;
  let gresit = citit !== "";
  try {
    for (;;) {
      const pin = await intrebare.cere(gresit);
      if (pin === null) return null;
      try {
        stocare?.setItem(CHEIE_PIN, pin);
      } catch {
        // Fără sessionStorage, PIN-ul merge doar pentru comanda aceasta.
      }
      r = await trimite(pin);
      if (!(await cerePin(r))) return r;
      gresit = true;
    }
  } finally {
    intrebare.gata();
  }
}
