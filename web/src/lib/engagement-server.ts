// Engagement-ul unei zone când panoul e legat la server (docs/02, „Engagement-ul unei zone”).
// Contractul nu are un endpoint de engagement, deci panoul îl calculează din ocuparea pe zone
// pe care o citește de la API, adunată într-un istoric cât stă deschis.
// Fișierul nu depinde la rulare de nimic din panou, ca să poată fi testat direct cu Node.
import type { components } from "./api/schema";
import type { Engagement } from "./engagement";

/** Ultimele 30 de minute din seară… */
export const FEREASTRA = 30;
/** …comparate cu ora dinainte. */
export const REFERINTA = 60;
// Praguri provizorii, alese pe seara simulată; în produs vin din panoul de admin.
/** Engagement-ul a scăzut cu cel puțin 35%. */
export const PRAG_SCADERE = 0.35;
/** Zona e sub 50% din capacitate. */
export const LOC_LIBER = 0.5;
/** În ora dinainte au fost în zonă, în medie, cel puțin 15 telefoane; sub atât, diferența poate fi întâmplătoare. */
export const MIN_TELEFOANE = 15;
/** Cel mai lung gol dintre două citiri, în minute din seară, peste care media nu mai spune nimic. */
export const GOL_MAXIM = 10;
/** Istoricul păstrează cel mult o citire pe minut din seară; ultima e mereu cea mai nouă. */
const PAS = 1;
/** „Cel puțin 35%” include și 35% exact, oricum ar rotunji calculul cu zecimale. */
const TOLERANTA = 1e-9;

type Occupancy = components["schemas"]["Occupancy"];

export type ZonaEsantion = {
  id: string;
  nume: string;
  /** Telefoanele din zonă; `null` când cifra e ascunsă (1–9 telefoane). */
  telefoane: number | null;
  /** Oamenii estimați de server pentru aceleași telefoane. */
  oameni: number | null;
  /** Oamenii față de capacitate; `null` când cifra e ascunsă sau zona nu are capacitate. */
  incarcare: number | null;
};

/** O citire a ocupării: zonele cu acces liber, fără promenadă, care nu poate fi promovată. */
export type Esantion = {
  /** Minutul din seară, de la 18:00. */
  min: number;
  /** Telefoanele din toate locurile cu acces liber, promenada inclusă; `null` când nu se știe. */
  liber: number | null;
  zone: ZonaEsantion[];
};

const cifra = (e: components["schemas"]["Estimate"], f: "people" | "devices") => (e.hidden ? null : (e[f] ?? null));

/** Citirea de la minutul `min`, din ocuparea dată de server. */
export function esantion(o: Occupancy, min: number): Esantion {
  const total = cifra(o.inside.total, "devices");
  // Locurile cu acces liber sunt incinta fără zonele cu bilet. O zonă cu bilet ascunsă are sub 10 telefoane,
  // deci rămâne în total: abaterea e mică, iar promenada nu dispare din calcul de fiecare dată când se întâmplă.
  const cuBilet = o.zones.filter((z) => z.requires_ticket).reduce((s, z) => s + (cifra(z.people.total, "devices") ?? 0), 0);
  return {
    min,
    liber: total === null ? null : Math.max(0, total - cuBilet),
    zone: o.zones
      .filter((z) => !z.requires_ticket)
      .map((z) => {
        const telefoane = cifra(z.people.total, "devices");
        const oameni = cifra(z.people.total, "people");
        const vizibil = telefoane !== null && oameni !== null;
        return {
          id: z.zone_id,
          nume: z.name,
          telefoane: vizibil ? telefoane : null,
          oameni: vizibil ? oameni : null,
          incarcare: !vizibil ? null : z.capacity ? oameni / z.capacity : (z.load ?? null),
        };
      }),
  };
}

/** Adaugă o citire. Dacă ceasul serii a dat înapoi, a început altă seară și istoricul o ia de la capăt. */
export function adauga(istoric: Esantion[], e: Esantion): Esantion[] {
  const ultim = istoric.at(-1);
  if (!ultim || e.min < ultim.min) return [e];
  // Ultima citire, dacă e la mai puțin de un minut de cea dinainte, e doar provizorie: o înlocuiește cea nouă.
  const penultim = istoric.at(-2);
  if (e.min === ultim.min || (penultim && ultim.min - penultim.min < PAS)) return [...istoric.slice(0, -1), e];
  return [...istoric, e];
}

type Medie = { liber: number; zone: Map<string, { telefoane: number; oameni: number }> };

/**
 * Media pe intervalul [de, pana): fiecare citire ține până la următoarea. `null` dacă istoricul nu acoperă tot
 * intervalul. O zonă lipsește din medie dacă a fost ascunsă în vreuna dintre citiri.
 */
function medie(istoric: Esantion[], de: number, pana: number): Medie | null {
  const start = istoric.findLastIndex((e) => e.min <= de);
  if (start < 0 || pana <= de) return null;
  let liber = 0;
  let acoperit = 0;
  const zone = new Map<string, { telefoane: number; oameni: number; durata: number }>();
  const ascunse = new Set<string>();
  for (let i = start; i < istoric.length - 1 && istoric[i].min < pana; i++) {
    const e = istoric[i];
    const urm = istoric[i + 1].min;
    const durata = Math.min(pana, urm) - Math.max(de, e.min);
    if (durata <= 0) continue;
    if (urm - e.min > GOL_MAXIM || e.liber === null) return null;
    liber += e.liber * durata;
    acoperit += durata;
    for (const z of e.zone) {
      if (z.telefoane === null || z.oameni === null) {
        ascunse.add(z.id);
        continue;
      }
      const s = zone.get(z.id) ?? { telefoane: 0, oameni: 0, durata: 0 };
      zone.set(z.id, { telefoane: s.telefoane + z.telefoane * durata, oameni: s.oameni + z.oameni * durata, durata: s.durata + durata });
    }
  }
  if (acoperit < pana - de - TOLERANTA) return null;
  const medii = new Map<string, { telefoane: number; oameni: number }>();
  for (const [id, s] of zone) {
    // O zonă care lipsește dintr-o citire nu are o medie pe tot intervalul.
    if (!ascunse.has(id) && s.durata >= acoperit - TOLERANTA) medii.set(id, { telefoane: s.telefoane / acoperit, oameni: s.oameni / acoperit });
  }
  return { liber: liber / acoperit, zone: medii };
}

/**
 * Schimbarea engagement-ului din ultimele 30 de minute față de ora dinainte, pentru zonele cu acces liber
 * cu destui oameni ca să fie măsurate. La o misiune, `fataDe` e ora cererii, ca zona să nu pară revenită
 * doar fiindcă și ora de referință a fost slabă.
 *
 * `null` cât timp istoricul nu acoperă cele 90 de minute: panoul spune atunci „se măsoară”.
 * Zonele ascunse (1–9 telefoane), acum sau în oricare dintre citiri, nu intră în calcul.
 */
export function engagementServer(istoric: Esantion[], t: number, fataDe = t): Engagement[] | null {
  const ultim = istoric.at(-1);
  if (!ultim || t < fataDe) return null;
  const acum = medie(istoric, t - FEREASTRA, t);
  const inainte = medie(istoric, fataDe - FEREASTRA - REFERINTA, fataDe - FEREASTRA);
  if (!acum || !inainte) return null;
  if (acum.liber === 0 || inainte.liber === 0) return [];
  return ultim.zone.flatMap((z) => {
    const a = acum.zone.get(z.id);
    const b = inainte.zone.get(z.id);
    if (z.telefoane === null || !a || !b || b.telefoane < MIN_TELEFOANE) return [];
    // Partea zonei din publicul locurilor cu acces liber, aplicată publicului de acum.
    const asteptat = (b.telefoane / inainte.liber) * acum.liber;
    const oameniPeTelefon = (a.oameni + b.oameni) / (a.telefoane + b.telefoane);
    return [
      {
        zona: z.id,
        nume: z.nume,
        schimbare: a.telefoane / asteptat - 1,
        // Estimare, deci rotunjită la zeci.
        pierduti: Math.max(0, Math.round(((asteptat - a.telefoane) * oameniPeTelefon) / 10) * 10),
      },
    ];
  });
}

/**
 * Zonele de promovat, cu scăderea cea mai mare întâi: engagement-ul a scăzut cu cel puțin 35%, iar zona
 * e acum sub 50% din capacitate. Contractul nu are prognoză pe zone, deci „peste o oră” nu se verifică.
 */
export function dePromovatServer(istoric: Esantion[], t: number): Engagement[] | null {
  const masurate = engagementServer(istoric, t);
  if (!masurate) return null;
  const ultim = istoric.at(-1)!;
  return masurate
    .filter((e) => {
      const incarcare = ultim.zone.find((z) => z.id === e.zona)?.incarcare ?? 0;
      return e.schimbare <= -PRAG_SCADERE + TOLERANTA && incarcare < LOC_LIBER;
    })
    .sort((a, b) => a.schimbare - b.schimbare);
}
