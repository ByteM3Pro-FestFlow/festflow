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

/** O comandă refuzată pentru PIN, care așteaptă PIN-ul dat în fereastră. */
type Asteptare = {
  /** Al câtelea a plecat: comenzile se repetă în ordinea în care au plecat, nu în cea a refuzurilor. */
  nr: number;
  trimite: (pin: string) => Promise<Response>;
  /** Toate PIN-urile cu care a fost refuzată (și cel ținut minte la prima plecare); cu niciunul nu mai pleacă. */
  refuzataCu: Set<string>;
  gata: (r: Response | null) => void;
  esec: (e: unknown) => void;
};

/** Comenzile care așteaptă, pe fereastră; `ruleaza` spune că fereastra e deja deschisă pentru ele. */
type Coada = { asteapta: Asteptare[]; ruleaza: boolean };
const cozi = new WeakMap<IntrebarePin, Coada>();
let numarate = 0;

function salveaza(stocare: Stocare | null | undefined, pin: string) {
  try {
    stocare?.setItem(CHEIE_PIN, pin);
  } catch {
    // Fără sessionStorage, PIN-ul merge doar pentru comenzile care așteaptă acum.
  }
}

/**
 * Fereastra, o singură dată pentru toate comenzile care așteaptă. La fiecare PIN dat, fiecare comandă care așteaptă
 * care nu a fost deja refuzată cu el pleacă o dată cu el, pe rând, în ordinea în care a plecat; cele refuzate din nou
 * rămân, iar fereastra le cere alt PIN („PIN greșit”). „Renunță” le scoate pe toate (`null`). Fereastra se închide când nu mai așteaptă nimeni.
 */
async function ruleaza(intrebare: IntrebarePin, coada: Coada, stocare: Stocare | null | undefined, gresit: boolean) {
  coada.ruleaza = true;
  const scoate = (a: Asteptare) => coada.asteapta.splice(coada.asteapta.indexOf(a), 1);
  try {
    while (coada.asteapta.length > 0) {
      const pin = await intrebare.cere(gresit);
      if (pin === null) {
        for (const a of coada.asteapta.splice(0)) a.gata(null);
        return;
      }
      salveaza(stocare, pin);
      // `find` pe lista vie: o comandă venită cât se repetă celelalte intră și ea, la locul ei. Un PIN cu care toate au
      // fost deja refuzate nu trimite nimic: fereastra spune pe loc „PIN greșit”.
      const neincercata = (x: Asteptare) => !x.refuzataCu.has(pin);
      for (let a = coada.asteapta.find(neincercata); a; a = coada.asteapta.find(neincercata)) {
        let r: Response;
        try {
          r = await a.trimite(pin);
        } catch (e) {
          scoate(a);
          a.esec(e);
          continue;
        }
        if (await cerePin(r)) {
          a.refuzataCu.add(pin);
          continue;
        }
        scoate(a);
        a.gata(r);
      }
      gresit = true;
    }
  } catch (e) {
    for (const a of coada.asteapta.splice(0)) a.esec(e);
  } finally {
    coada.ruleaza = false;
    intrebare.gata();
  }
}

/**
 * Trimite o scriere cu PIN-ul ținut minte. La 401 `pin` comanda așteaptă PIN-ul în fereastra paginii, una singură
 * pentru toate comenzile refuzate, și pleacă din nou o dată pentru fiecare PIN dat, până trece sau omul renunță (`null`:
 * comanda nu mai pleacă). Dacă între timp s-a ținut minte un PIN nou (dat pentru altă comandă), comanda încearcă întâi
 * o dată cu el, fără fereastră. Nicio comandă nu pleacă de două ori cu același PIN, nici cu unul refuzat mai demult, și
 * niciuna nu se pierde. Fără fereastră înregistrată, 401 ajunge la cine a cerut.
 */
export async function cuPin(
  trimite: (pin: string) => Promise<Response>,
  { stocare = stocareaBrowserului(), intrebare = intrebareaPaginii }: { stocare?: Stocare | null; intrebare?: IntrebarePin | null } = {},
): Promise<Response | null> {
  const nr = ++numarate;
  const citit = citeste(stocare);
  let r = await trimite(citit);
  if (!intrebare || !(await cerePin(r))) return r;
  const refuzataCu = new Set([citit]);
  const cozii = () => {
    let coada = cozi.get(intrebare);
    if (!coada) cozi.set(intrebare, (coada = { asteapta: [], ruleaza: false }));
    return coada;
  };
  // Cât a fost comanda pe drum, omul poate să fi dat PIN-ul în fereastră (pentru altă comandă) sau în alt loc: dacă
  // PIN-ul ținut minte acum e unul cu care comanda nu a fost încă refuzată, ea pleacă o dată cu el, fără fereastră. Cu
  // fereastra deschisă, comanda intră în așteptarea ei, ca până acum, și pleacă acolo cu PIN-ul dat.
  const acum = citeste(stocare);
  if (!cozii().ruleaza && !refuzataCu.has(acum)) {
    r = await trimite(acum);
    if (!(await cerePin(r))) return r;
    refuzataCu.add(acum);
  }
  const c = cozii();
  const gresit = [...refuzataCu].some((p) => p !== "");
  return new Promise((gata, esec) => {
    c.asteapta.push({ nr, trimite, refuzataCu, gata, esec });
    c.asteapta.sort((x, y) => x.nr - y.nr);
    if (!c.ruleaza) void ruleaza(intrebare, c, stocare, gresit);
  });
}

/** PIN-ul ținut minte, sau „” fără el ori fără sessionStorage. */
function citeste(stocare: Stocare | null | undefined): string {
  try {
    return stocare?.getItem(CHEIE_PIN) ?? "";
  } catch {
    return "";
  }
}
