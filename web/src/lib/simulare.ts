// Simularea din browser: rezerva panoului cât timp serverul nu are o seară pornită.
// Toate cifrele ies din aceleași telefoane virtuale, deci se potrivesc între ele.
import { PORTI, PROMENADA, type Punct, ZONE, type Zona, type ZonaId } from "./harta";
import { ARTISTI, SEARA_MIN } from "./program";
import { type Etapa, itinerar, pozitie } from "./trasee";

/** Câți oameni reprezintă un telefon (factorul de scalare din docs/02). */
export const SCALARE = 25;
/** Valoare provizorie; în produs vine din panoul de admin. */
export const VIZITATORI_PER_ANGAJAT = 250;
const PAS = 15;
const TELEFOANE_BILET = 2400;
const TELEFOANE_PROMENADA = 840;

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
  etape: Etapa[];
};

function generator(samanta: number) {
  let a = samanta;
  return () => {
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

type Plan = Omit<Telefon, "etape">;

function creeazaTelefoane(): Telefon[] {
  const r = generator(20250712);
  const normal = (medie: number, abatere: number) =>
    medie + abatere * Math.sqrt(-2 * Math.log(1 - r())) * Math.cos(2 * Math.PI * r());
  const alege = (candidati: number[]) => {
    let x = r() * candidati.reduce((s, i) => s + ARTISTI[i].popularitate, 0);
    return candidati.find((i) => (x -= ARTISTI[i].popularitate) <= 0) ?? candidati[0];
  };

  const cuBilet = Array.from({ length: TELEFOANE_BILET }, (_, id): Plan => {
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
  const promenada = Array.from({ length: TELEFOANE_PROMENADA }, (_, i): Plan => {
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
  return [...cuBilet, ...promenada].map((p) => ({
    ...p,
    etape: itinerar(p.soseste, p.pleaca, (t) => destinatie(p, t), generator(p.id + 1)),
  }));
}

const inauntru = (p: Telefon, t: number) => p.soseste <= t && t < p.pleaca;
const oameni = (telefoane: number) => Math.round(telefoane * SCALARE);
const numara = (lista: Telefon[], test: (p: Telefon) => boolean) =>
  lista.reduce((n, p) => n + (test(p) ? 1 : 0), 0);

const LA_FAVORIT = Object.entries<number>({ arena: 0.92, "food-corner": 0.04, beraria: 0.02, [PROMENADA]: 0.02 });
const INTRE_CONCERTE = Object.entries<number>({
  arena: 0.7,
  "food-corner": 0.08,
  "scena-centrala": 0.06,
  [PROMENADA]: 0.04,
  "muzeul-planetelor": 0.03,
  beraria: 0.025,
  "parc-distractii": 0.02,
  "loc-joaca": 0.02,
  "sala-comedie": 0.02,
  "space-theatre": 0.005,
});
const FARA_BILET = Object.entries<number>({
  "scena-centrala": 0.27,
  [PROMENADA]: 0.18,
  "food-corner": 0.15,
  "muzeul-planetelor": 0.13,
  "loc-joaca": 0.09,
  "parc-distractii": 0.09,
  beraria: 0.06,
  "space-theatre": 0.03,
});
/** Cât din timpul petrecut înăuntru e mers pe alei, deci promenadă, oriunde ar vrea omul să ajungă. */
const PE_DRUM = { bilet: 0.1, faraBilet: 0.2 };

/** Cum se împart pe zone cei ca telefonul dat, la momentul t. */
function impartire(p: Plan, t: number): [ZonaId, number][] {
  if (!p.bilet) return FARA_BILET;
  const cantaFavorit = p.favoriti.some((i) => ARTISTI[i].start <= t && t < ARTISTI[i].final);
  return cantaFavorit ? LA_FAVORIT : INTRE_CONCERTE;
}

/** Incident din scenariul serii: între orele astea, cei mai mulți ocolesc zona. Prognoza nu știe de el. */
const SCADERE = { zona: "muzeul-planetelor", de: 280, pana: 420, ocolesc: 0.75, merg: PROMENADA };

/** Unde vrea să fie telefonul la momentul t; se răzgândește cel mult o dată la 30 de minute sau când cântă un favorit. */
function destinatie(p: Plan, t: number): ZonaId {
  const r = generator(p.id * 7919 + Math.floor((t + (p.id % 30)) / 30) * 104729);
  let x = r();
  const parti = impartire(p, t);
  const zona = (parti.find(([, parte]) => (x -= parte) < 0) ?? parti[0])[0];
  const ocoleste = zona === SCADERE.zona && t >= SCADERE.de && t < SCADERE.pana && r() < SCADERE.ocolesc;
  return ocoleste ? SCADERE.merg : zona;
}

export const TELEFOANE = creeazaTelefoane();

const etapaLa = (p: Telefon, t: number) => (inauntru(p, t) ? p.etape.find((e) => t < e.pana) : undefined);

export type PunctHarta = { id: number; pct: Punct; bilet: boolean };

/** Pozițiile de pe hartă, cu aceleași date ca `LiveDot` din contracte. */
export function puncteHarta(lista: Telefon[], t: number): PunctHarta[] {
  const puncte: PunctHarta[] = [];
  for (const p of lista) {
    const e = etapaLa(p, t);
    if (e) puncte.push({ id: p.id, pct: pozitie(e, t, ((p.id % 21) - 10) / 10), bilet: p.bilet });
  }
  return puncte;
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
  prezis: number | null;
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

/** O cifră despre oameni: `null` când e ascunsă fiindcă grupul e prea mic, `undefined` când sursa nu o dă. */
export type Cifra = number | null | undefined;

/** Ca `status` din contract: concertul urmează, e pe scenă acum sau s-a terminat. */
export type StareConcert = "upcoming" | "live" | "ended";

export const stareConcert = (start: number, final: number, t: number): StareConcert =>
  t < start ? "upcoming" : t < final ? "live" : "ended";

/**
 * Cu cât timp înainte de start se oprește prognoza unui artist. `pondere` nu așteaptă pe nimeni din cei fără semnal
 * în mai puțin de 30 de minute, deci la ora de start ar ajunge la măsurătoare și diferența ar fi mereu zero.
 * Serverul (`forecast.py`) îngheață cardul chiar la start și numără neplecații cu rata de bază; cifrele nu sunt identice.
 */
const INCHIDERE_PROGNOZA = 30;

export type CardArtist = {
  id: string;
  nume: string;
  start: number;
  final: number;
  /** Din `status` pe server; în simulare, din ora curentă. */
  stare: StareConcert;
  total: Cifra;
  inauntru: Cifra;
  laTimp: Cifra;
  intarzie: Cifra;
  neplecati: Cifra;
  plecati: Cifra;
  /** `expected_at_start`: audiența estimată la ora de start. */
  prognoza: Cifra;
  /** `actual_at_start`: câți dintre ei erau în perimetru la start; `undefined` înainte de start. */
  masurat: Cifra;
};

export function stareArtist(artist: number, t: number): CardArtist {
  const fani = telefoaneleFanilor(artist);
  const { id, nume, start, final } = ARTISTI[artist];
  const peDrum = fani.filter((p) => p.porneste <= t && t < p.soseste);
  // Aceeași definiție ca pe server (docs/02): înăuntru numărat întreg, pe drum după ETA, neplecații cu rata de bază.
  const prognozaLa = Math.min(t, start - INCHIDERE_PROGNOZA);
  return {
    id,
    nume,
    start,
    final,
    stare: stareConcert(start, final, t),
    prognoza: oameni(fani.reduce((n, p) => n + pondere(p, prognozaLa, start), 0)),
    masurat: t < start ? undefined : oameni(numara(fani, (p) => inauntru(p, start))),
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
    const peDrum = p.bilet ? PE_DRUM.bilet : PE_DRUM.faraBilet;
    const adauga = (zona: ZonaId, parte: number) => asteptati.set(zona, (asteptati.get(zona) ?? 0) + prezenta * parte);
    adauga(PROMENADA, peDrum);
    for (const [zona, parte] of impartire(p, s)) adauga(zona, parte * (1 - peDrum));
  }
  return asteptati;
}

export type StareZona = Zona & {
  oameni: Cifra;
  incarcare: number | null;
  incarcareOra: number | null;
  timpMediu: number | null;
  /** Diferența în oameni față de acum 30 de minute sau, de pe server, doar direcția față de acum 15. */
  tendinta: number | "up" | "down" | "flat" | null;
  treceri: number | null;
  /** `null` când nu se știe câți oameni sunt: zona nu cere și nu cedează angajați. */
  necesar: number | null;
};

export function stareZone(lista: Telefon[], t: number): StareZona[] {
  const pesteOra = prognozaZone(lista, t, Math.min(SEARA_MIN, t + 60));
  const acum = new Map<ZonaId, number>();
  const inainte = new Map<ZonaId, number>();
  const vizite = new Map<ZonaId, { minute: number; numar: number }>();
  const plus = (m: Map<ZonaId, number>, z?: ZonaId) => z && m.set(z, (m.get(z) ?? 0) + 1);
  let intrariPerimetru = 0;

  for (const p of lista) {
    if (p.soseste > t) continue;
    intrariPerimetru++;
    plus(acum, etapaLa(p, t)?.zona);
    plus(inainte, etapaLa(p, t - 30)?.zona);
    for (const e of p.etape) {
      if (e.de >= t) break;
      const v = vizite.get(e.zona) ?? { minute: 0, numar: 0 };
      vizite.set(e.zona, { minute: v.minute + Math.min(t, e.pana) - e.de, numar: v.numar + 1 });
    }
  }

  return ZONE.map((z) => {
    const n = oameni(acum.get(z.id) ?? 0);
    const nOra = oameni(pesteOra.get(z.id) ?? 0);
    const v = vizite.get(z.id);
    // Senzorul numără toate trecerile, deci puțin peste estimarea din aplicație.
    const treceri = z.id === PROMENADA ? intrariPerimetru : (v?.numar ?? 0);
    return {
      ...z,
      oameni: n,
      incarcare: z.capacitate && n / z.capacitate,
      incarcareOra: z.capacitate && nOra / z.capacitate,
      timpMediu: v ? Math.round(v.minute / v.numar) : null,
      tendinta: n - oameni(inainte.get(z.id) ?? 0),
      treceri: z.senzor ? Math.round(treceri * SCALARE * 1.04) : null,
      /** Pentru vârful dintre acum și ora următoare. */
      necesar: Math.ceil(Math.max(n, nOra) / VIZITATORI_PER_ANGAJAT),
    };
  });
}

export type StarePoarta = (typeof PORTI)[number] & { intrari: Cifra };

/** Câți oameni au intrat pe fiecare poartă în ultimele 30 de minute. */
export function starePorti(lista: Telefon[], t: number): StarePoarta[] {
  const recent = (la: number) => la > t - 30 && la <= t;
  return PORTI.map((g) => ({
    ...g,
    intrari: oameni(
      lista.reduce(
        (n, p) =>
          n +
          (g.zona === PROMENADA
            ? Number(recent(p.soseste) && p.etape[0]?.dela.poarta === g.id)
            : p.etape.filter((e) => e.zona === g.zona && recent(e.de)).length),
        0,
      ),
    ),
  }));
}

const numar = new Intl.NumberFormat("ro-RO");
/** Grupurile mici nu se arată niciodată exact; ascuns nu înseamnă zero, deci zero se vede ca zero. */
export const afiseaza = (n: Cifra) =>
  n === undefined ? "–" : n === null ? "prea puțini" : n > 0 && n < 10 ? "sub 10" : numar.format(n);
