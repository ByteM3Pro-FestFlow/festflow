// Textele cardurilor de porți. Fiecare cifră vine calculată de backend; aici doar se formatează.
// În special lipsa de angajați se ia din câmpul `lipsa`, nu se socotește din necesari, prezenți și pe drum.
import { textCifra, textDurata, textNumar, textVizitatori } from "./text.ts";
import type { Cifra, PoartaPersonal } from "./tipuri";

/** `lipsa`: textul care cere atenție (culoarea de eroare); `discret`: text estompat; `vechi`: culoarea de avertizare. */
export type Ton = "lipsa" | "discret" | "vechi";

type Tablou = Pick<PoartaPersonal, "deschisa" | "necesari" | "prezenti" | "lipsa">;

/**
 * Backendul nu are tabloul operațional al porții (simulatorul nu l-a trimis): nu se știe dacă e deschisă, câți angajați
 * are sau îi trebuie. Atunci se arată „fără date”, niciodată zero sau „Acoperit”.
 */
export const faraTablou = (p: Tablou): boolean =>
  p.deschisa === null && p.necesari === null && p.prezenti === null && p.lipsa === null;

/** Câți angajați lipsesc la poartă, cum spune backendul. `null` când doar lipsa nu se știe. */
export function textLipsa(p: Tablou): { text: string; ton: Ton } | null {
  if (faraTablou(p)) return { text: "Fără date", ton: "discret" };
  if (p.deschisa === false) return { text: "Închisă", ton: "discret" };
  // O lipsă care nu e număr nu se arată; altfel semnul ei spune ce lipsește sau ce e în plus.
  if (p.lipsa === null || !Number.isFinite(p.lipsa)) return null;
  if (p.lipsa > 0) return { text: p.lipsa === 1 ? "Lipsește 1" : `Lipsesc ${p.lipsa}`, ton: "lipsa" };
  if (p.lipsa === 0) return { text: "Acoperit", ton: "discret" };
  return { text: `${-p.lipsa} în plus`, ton: "discret" };
}

/** Câți vizitatori sosesc în 15 minute: un grup sub 10 este „prea puțini”, chiar dacă vine ca valoare. */
export const textSosiri = (c: Cifra): string => (c.fel === "valoare" ? textVizitatori(c.n) : textCifra(c));

const SURSE: Record<PoartaPersonal["sursa"], string> = {
  zone_apropiere: "din zonele de apropiere",
  impartire: "Estimare: împărțit după intrările recente",
  intrari: "din intrările și coada măsurate",
};

/** De unde vine estimarea și de când; o poartă învechită spune doar cât de vechi sunt datele. */
export function textSursa(p: Pick<PoartaPersonal, "sursa" | "laOra" | "invechit" | "vechimeSec">): { text: string; ton: Ton } {
  if (p.invechit) {
    const vechi = Number.isFinite(p.vechimeSec) ? `date vechi de ${Math.max(1, Math.floor(p.vechimeSec / 60))} min` : "date vechi";
    // Estimarea prin împărțire rămâne marcată și când e veche.
    return { text: p.sursa === "impartire" ? `Estimare · ${vechi}` : vechi, ton: "vechi" };
  }
  return { text: `${SURSE[p.sursa]} · ${p.laOra}`, ton: "discret" };
}

/**
 * Cum se colorează cifrele unei porți. Sosirile împărțite după intrări sunt o estimare mai slabă, deci estompate;
 * la o poartă învechită totul e estompat, dar cifrele rămân ultimele primite.
 */
export function aspectPoarta(p: Pick<PoartaPersonal, "sursa" | "invechit"> & Tablou): {
  sosiri: "normal" | "estompat";
  angajati: "angajat" | "estompat";
  rest: "normal" | "estompat";
} {
  if (p.invechit) return { sosiri: "estompat", angajati: "estompat", rest: "estompat" };
  return { sosiri: p.sursa === "impartire" ? "estompat" : "normal", angajati: faraTablou(p) ? "estompat" : "angajat", rest: "normal" };
}

/** Angajații porții: prezenți din necesari; la o poartă închisă, doar prezenții. */
export function textAngajati(p: Tablou): { text: string; eticheta: string } {
  if (faraTablou(p)) return { text: "–", eticheta: "angajați: fără tablou operațional" };
  if (p.deschisa === false) return { text: textNumar(p.prezenti), eticheta: "angajați" };
  return { text: `${textNumar(p.prezenti)} / ${textNumar(p.necesari)}`, eticheta: "angajați, din necesari" };
}

/** „coadă 140 · 6 min · 2 pe drum”; o parte necunoscută sau zero lipsește. Gol când nu rămâne nimic. */
export function linieCoada(p: Pick<PoartaPersonal, "coada" | "asteptareSec" | "peDrum"> & Tablou): string {
  if (faraTablou(p)) return "";
  const parti: string[] = [];
  // O cifră care nu e număr sau e negativă se arată ca liniuță, nu se lasă deoparte ca una lipsă.
  const rea = (n: number | null) => n !== null && (!Number.isFinite(n) || n < 0);
  if (rea(p.coada)) parti.push("coadă –");
  else if (p.coada !== null && p.coada > 0) parti.push(p.coada < 10 ? "prea puțini la coadă" : `coadă ${textVizitatori(p.coada)}`);
  if (rea(p.asteptareSec)) parti.push("așteptare –");
  else if (p.asteptareSec !== null && p.asteptareSec > 0) parti.push(textDurata(p.asteptareSec));
  if (rea(p.peDrum)) parti.push("– pe drum");
  else if (p.peDrum !== null && p.peDrum > 0) parti.push(`${textNumar(p.peDrum)} pe drum`);
  return parti.join(" · ");
}
