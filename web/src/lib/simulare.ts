// Date simulate pentru schița panoului, până există contractele și API-ul.
// Toate cifrele ies din aceleași telefoane virtuale, deci se potrivesc între ele.
import { ARTISTI, SEARA_MIN } from "./program";

/** Câți oameni reprezintă un telefon (factorul de scalare din docs/02). */
export const SCALARE = 5;
/** Valoare provizorie; în produs vine din panoul de admin. */
export const VIZITATORI_PER_ANGAJAT = 75;
const PAS = 15;
const TELEFOANE_BILET = 1200;
const TELEFOANE_PROMENADA = 420;

export type Telefon = {
  id: number;
  bilet: boolean;
  favoriti: number[];
  planSosire: number;
  planPlecare: number;
  /** Când pornește spre festival; din acest moment are ETA. */
  porneste: number;
  soseste: number;
  pleaca: number;
};

// Numele vin din docs; capacitățile sunt provizorii până la harta demo.
export const ZONE = [
  { id: "arena", nume: "Arena", capacitate: 2500, senzor: true },
  { id: "centrala", nume: "Scena centrală", capacitate: 800, senzor: false },
  { id: "promenada", nume: "Promenada", capacitate: 1000, senzor: true },
  { id: "baruri", nume: "Baruri", capacitate: 700, senzor: false },
  { id: "comedie", nume: "Sala de comedie", capacitate: 200, senzor: false },
] as const;
export type ZonaId = (typeof ZONE)[number]["id"];

function generator(samanta: number) {
  let a = samanta;
  return () => {
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function creeazaTelefoane(): Telefon[] {
  const r = generator(20250712);
  const normal = (medie: number, abatere: number) =>
    medie + abatere * Math.sqrt(-2 * Math.log(1 - r())) * Math.cos(2 * Math.PI * r());
  const alege = (candidati: number[]) => {
    let x = r() * candidati.reduce((s, i) => s + ARTISTI[i].popularitate, 0);
    return candidati.find((i) => (x -= ARTISTI[i].popularitate) <= 0) ?? candidati[0];
  };

  const cuBilet = Array.from({ length: TELEFOANE_BILET }, (_, id): Telefon => {
    const principal = alege(ARTISTI.map((_, i) => i));
    const favoriti = new Set([principal]);
    const aproape = ARTISTI.flatMap((a, i) =>
      Math.abs(a.start - ARTISTI[principal].start) <= 170 ? [i] : [],
    );
    for (let k = 0; k < 1 + Math.floor(r() * 3); k++) favoriti.add(alege(aproape));
    const lista = [...favoriti].sort((a, b) => a - b);

    const planSosire = Math.max(0, ARTISTI[lista[0]].start - 30);
    const planPlecare = Math.min(SEARA_MIN, ARTISTI[lista[lista.length - 1]].final + 20);
    const intarziere = normal(6, 14) + (r() < 0.22 ? 20 + r() * 40 : 0);
    const nuVine = r() < 0.1;
    const soseste = nuVine ? Infinity : Math.max(0, planSosire + intarziere);
    const prelungire = r() < 0.15 ? 60 + r() * 60 : normal(0, 12);
    return {
      id,
      bilet: true,
      favoriti: lista,
      planSosire,
      planPlecare,
      porneste: soseste - (25 + r() * 65),
      soseste,
      pleaca: Math.max(soseste + 20, planPlecare + prelungire),
    };
  });

  // Fără bilet nu există urmărire în afara perimetrului, deci nici ETA.
  const promenada = Array.from({ length: TELEFOANE_PROMENADA }, (_, i): Telefon => {
    const soseste = Math.max(0, normal(170, 110));
    const pleaca = soseste + 40 + r() * 170;
    return {
      id: TELEFOANE_BILET + i,
      bilet: false,
      favoriti: [],
      planSosire: soseste,
      planPlecare: pleaca,
      porneste: soseste,
      soseste,
      pleaca,
    };
  });
  return [...cuBilet, ...promenada];
}

export const TELEFOANE = creeazaTelefoane();

const inauntru = (p: Telefon, t: number) => p.soseste <= t && t < p.pleaca;
const oameni = (telefoane: number) => Math.round(telefoane * SCALARE);
const numara = (lista: Telefon[], test: (p: Telefon) => boolean) =>
  lista.reduce((n, p) => n + (test(p) ? 1 : 0), 0);

type Impartire = Partial<Record<ZonaId, number>>;
const LA_FAVORIT: Impartire = { arena: 0.9, baruri: 0.1 };
const INTRE_CONCERTE: Impartire = { arena: 0.4, baruri: 0.22, centrala: 0.18, promenada: 0.14, comedie: 0.06 };
const FARA_BILET: Impartire = { promenada: 0.5, centrala: 0.25, baruri: 0.25 };

/** Cum se împart pe zone cei ca telefonul dat, la momentul t. */
function impartire(p: Telefon, t: number): Impartire {
  if (!p.bilet) return FARA_BILET;
  const cantaFavorit = p.favoriti.some((i) => ARTISTI[i].start <= t && t < ARTISTI[i].final);
  return cantaFavorit ? LA_FAVORIT : INTRE_CONCERTE;
}

function zonaLa(p: Telefon, t: number): ZonaId {
  let x = generator(p.id * 7919 + Math.floor(t / 30) * 104729)();
  const parti = Object.entries(impartire(p, t)) as [ZonaId, number][];
  return (parti.find(([, parte]) => (x -= parte) < 0) ?? parti[0])[0];
}

export function telefoaneleFanilor(artist: number | null) {
  return artist === null ? TELEFOANE : TELEFOANE.filter((p) => p.favoriti.includes(artist));
}

export function cifre(lista: Telefon[], t: number) {
  const bilet = oameni(numara(lista, (p) => p.bilet && inauntru(p, t)));
  const promenada = oameni(numara(lista, (p) => !p.bilet && inauntru(p, t)));
  return {
    bilet,
    promenada,
    total: bilet + promenada,
    sosesc30: oameni(
      numara(lista, (p) => p.bilet && p.porneste <= t && t < p.soseste && p.soseste <= t + 30),
    ),
    plecatiOra: oameni(numara(lista, (p) => p.pleaca > t - 60 && p.pleaca <= t)),
  };
}

export type PunctCurba = {
  min: number;
  prezis: number;
  corectat: number | null;
  masurat: number | null;
};

/** Cât de probabil e ca un telefon cu bilet să fie înăuntru la ora s, după ce știm la ora t. */
function pondere(p: Telefon, t: number, s: number) {
  if (t >= p.pleaca) return 0;
  if (p.soseste <= t) return s < Math.max(p.planPlecare, t + 15) ? 1 : 0;
  if (p.porneste <= t) return s >= p.soseste && s < Math.max(p.planPlecare, p.soseste + 20) ? 1 : 0;
  // Niciun semnal încă: rata de prezență de bază, tot mai mică dacă ora planificată a trecut.
  const sosire = Math.max(p.planSosire, t + 30);
  return s >= sosire && s < p.planPlecare ? (t > p.planSosire + 45 ? 0.2 : 0.88) : 0;
}

/** Publicul cu bilet: prezis din preferințe, corectat cu ETA de acum încolo, măsurat până acum. */
export function curbe(lista: Telefon[], t: number): PunctCurba[] {
  const cuBilet = lista.filter((p) => p.bilet);
  const minute = new Set([t]);
  for (let m = 0; m <= SEARA_MIN; m += PAS) minute.add(m);
  return [...minute]
    .sort((a, b) => a - b)
    .map((s) => ({
      min: s,
      prezis: oameni(numara(cuBilet, (p) => p.planSosire <= s && s < p.planPlecare)),
      masurat: s <= t ? oameni(numara(cuBilet, (p) => inauntru(p, s))) : null,
      corectat: s >= t ? oameni(cuBilet.reduce((n, p) => n + pondere(p, t, s), 0)) : null,
    }));
}

export function stareArtist(artist: number, t: number) {
  const fani = telefoaneleFanilor(artist);
  const { start } = ARTISTI[artist];
  const peDrum = fani.filter((p) => p.porneste <= t && t < p.soseste);
  return {
    total: oameni(fani.length),
    inauntru: oameni(numara(fani, (p) => inauntru(p, t))),
    laTimp: oameni(numara(peDrum, (p) => p.soseste <= start)),
    intarzie: oameni(numara(peDrum, (p) => p.soseste > start)),
    neplecati: oameni(numara(fani, (p) => p.porneste > t)),
    plecati: oameni(numara(fani, (p) => p.pleaca <= t)),
  };
}

/** Oamenii așteptați pe fiecare zonă la ora s. Promenada nu are ETA: presupunem că rămâne ca acum. */
function prognozaZone(lista: Telefon[], t: number, s: number) {
  const asteptati = new Map<ZonaId, number>();
  for (const p of lista) {
    const prezenta = p.bilet ? pondere(p, t, s) : inauntru(p, t) ? 1 : 0;
    if (prezenta === 0) continue;
    for (const [zona, parte] of Object.entries(impartire(p, s)) as [ZonaId, number][]) {
      asteptati.set(zona, (asteptati.get(zona) ?? 0) + prezenta * parte);
    }
  }
  return asteptati;
}

export function stareZone(lista: Telefon[], t: number) {
  const pesteOra = prognozaZone(lista, t, Math.min(SEARA_MIN, t + 60));
  const acum = new Map<ZonaId, number>();
  const inainte = new Map<ZonaId, number>();
  const vizite = new Map<ZonaId, { minute: number; numar: number }>();
  const intrariArena = new Set<number>();
  let intrariPerimetru = 0;

  for (const p of lista) {
    if (p.soseste > t) continue;
    intrariPerimetru++;
    if (inauntru(p, t)) acum.set(zonaLa(p, t), (acum.get(zonaLa(p, t)) ?? 0) + 1);
    if (inauntru(p, t - 30)) {
      const z = zonaLa(p, t - 30);
      inainte.set(z, (inainte.get(z) ?? 0) + 1);
    }
    // Vizitele: intervale consecutive în aceeași zonă, până acum sau până la plecare.
    const sfarsit = Math.min(t, p.pleaca);
    let zona: ZonaId | null = null;
    let inceput = p.soseste;
    const inchide = (la: number) => {
      if (!zona || la <= inceput) return;
      const v = vizite.get(zona) ?? { minute: 0, numar: 0 };
      vizite.set(zona, { minute: v.minute + la - inceput, numar: v.numar + 1 });
      if (zona === "arena") intrariArena.add(p.id);
    };
    for (let s = p.soseste; s < sfarsit; s += 5) {
      const z = zonaLa(p, s);
      if (z !== zona) {
        inchide(s);
        zona = z;
        inceput = s;
      }
    }
    inchide(sfarsit);
  }

  return ZONE.map((z) => {
    const n = oameni(acum.get(z.id) ?? 0);
    const nOra = oameni(pesteOra.get(z.id) ?? 0);
    const v = vizite.get(z.id);
    // Senzorul numără toate trecerile, deci puțin peste estimarea din aplicație.
    const treceri = z.id === "arena" ? intrariArena.size : intrariPerimetru;
    return {
      ...z,
      oameni: n,
      incarcare: n / z.capacitate,
      incarcareOra: nOra / z.capacitate,
      timpMediu: v ? Math.round(v.minute / v.numar) : null,
      tendinta: n - oameni(inainte.get(z.id) ?? 0),
      treceri: z.senzor ? Math.round(treceri * SCALARE * 1.04) : null,
      /** Pentru vârful dintre acum și ora următoare. */
      necesar: Math.ceil(Math.max(n, nOra) / VIZITATORI_PER_ANGAJAT),
    };
  });
}

const numar = new Intl.NumberFormat("ro-RO");
/** Grupurile sub 10 persoane nu se arată niciodată exact. */
export const afiseaza = (n: number) => (n < 10 ? "sub 10" : numar.format(n));
