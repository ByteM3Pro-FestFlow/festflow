// O cerere către echipă: adminul întreabă cine poate merge, angajații răspund.
//
// REZERVĂ FĂRĂ SERVER pentru redistribuire. Sondajul „Poți merge la …?” pornește din „Unde e nevoie de oameni” doar
// când personalul se calculează în panou (`lib/personal.ts`): flagul oprit, simularea locală sau un server fără
// tabloul operațional. Când serverul trimite personalul (AGENT_UI=1), mutările le propune agentul și din acel bloc nu
// pornește niciun sondaj. Rămâne pentru acele cazuri și pentru promovarea zonelor (`cerePromovare`), care nu are încă
// un echivalent pe server.
import type { Promovare } from "./engagement";
import type { ZonaId } from "./harta";
import { type Nevoie, type Personal, MOBILI } from "./personal";

export type Angajat = { id: string; nume: string; zona: ZonaId };
export type Raspuns = { id: string; nume: string; zona: ZonaId; poate: boolean; la: number; simulat: boolean };
/** Din zona `de` sunt întrebați toți cei `intrebati`, dar pleacă cel mult `cati`, ca zona să nu rămână descoperită. */
type Grup = { de: ZonaId; nume: string; cati: number; intrebati: number };

export type Cerere = {
  id: number;
  zona: ZonaId;
  numeZona: string;
  /** Minutul din seară la care a fost trimisă. */
  trimisa: number;
  grupuri: Grup[];
  /** Răspunsurile date din panou; colegii simulați se calculează separat. */
  raspunsuri: Raspuns[];
  inchisa: null | { anulata: boolean; alesi: string[] };
  /** Doar la promovare: unde stau angajații ca să invite oamenii în `zona` și dacă s-au întors. */
  promovare?: { numeLoc: string; terminata: boolean };
};

export function creeazaCerere(n: Nevoie, personal: Personal, trimisa: number, acum: number): Cerere {
  return {
    id: acum,
    zona: n.zona.id,
    numeZona: n.zona.nume,
    trimisa,
    grupuri: n.mutari.map((m) => ({ ...m, intrebati: personal[m.de] })),
    raspunsuri: [],
    inchisa: null,
  };
}

export const mobiliLiberi = (personal: Personal, cereri: Cerere[]) =>
  Math.max(0, personal[MOBILI] - (rezervati(cereri)[MOBILI] ?? 0));

export function cerePromovare(p: Promovare, liberi: number, trimisa: number, acum: number): Cerere {
  return {
    id: acum,
    zona: p.zona,
    numeZona: p.nume,
    trimisa,
    grupuri: [{ de: MOBILI, nume: "Fără zonă fixă", cati: Math.min(p.angajati, liberi), intrebati: liberi }],
    raspunsuri: [],
    inchisa: null,
    promovare: { numeLoc: p.numeLoc, terminata: false },
  };
}

/** Misiunea e în curs: angajații confirmați sunt pe teren. */
export const inMisiune = (c: Cerere) => !!c.promovare && !c.promovare.terminata && !!c.inchisa && !c.inchisa.anulata;

/** Angajații se întorc în grupul fără zonă fixă. */
export function termina(c: Cerere, personal: Personal): { cerere: Cerere; personal: Personal } {
  if (!c.promovare || !c.inchisa || !inMisiune(c)) return { cerere: c, personal };
  return {
    cerere: { ...c, promovare: { ...c.promovare, terminata: true } },
    personal: { ...personal, [MOBILI]: personal[MOBILI] + c.inchisa.alesi.length },
  };
}

const PRENUME = [
  "Ana", "Mihai", "Ioana", "Radu", "Elena", "Vlad", "Maria", "Paul", "Irina", "Dan", "Alina", "Sorin",
  "Bianca", "Tudor", "Carmen", "Victor", "Daria", "Cezar", "Oana", "Filip", "Raluca", "Matei", "Simona", "Luca",
];

function amestec(a: number, b: number) {
  let t = Math.imul(a ^ (a >>> 15), 0x2c1b3c6d) ^ Math.imul(b + 0x9e3779b9, 0x297a2d39);
  t = Math.imul(t ^ (t >>> 12), 0x2c1b3c6d);
  return ((t ^ (t >>> 15)) >>> 0) / 4294967296;
}

/** Colegii virtuali răspund în primele 20 de secunde. Un loc din fiecare zonă rămâne liber, pentru cine testează. */
function raspunsuriSimulate(c: Cerere): Raspuns[] {
  let nr = 0;
  return c.grupuri.flatMap((g) => {
    const reali = c.raspunsuri.filter((r) => r.zona === g.de).length;
    const virtuali = Math.max(0, g.intrebati - Math.max(1, reali));
    return Array.from({ length: virtuali }, (_, i): Raspuns => {
      const k = nr++;
      return {
        id: `virtual-${g.de}-${i}`,
        nume: PRENUME[(k + (c.id % PRENUME.length)) % PRENUME.length],
        zona: g.de,
        poate: amestec(c.id, k * 2) < 0.7,
        la: c.id + 1500 + amestec(c.id, k * 2 + 1) * 18500,
        simulat: true,
      };
    });
  });
}

/** Situația cererii la momentul `acum`: cine poate, cine nu, cine pleacă dacă adminul confirmă. */
export function situatie(c: Cerere, acum: number) {
  const venite = [...c.raspunsuri, ...raspunsuriSimulate(c)].filter((r) => r.la <= acum).sort((a, b) => a.la - b.la);
  const grupuri = c.grupuri.map((g) => {
    const ale = venite.filter((r) => r.zona === g.de);
    const pot = ale.filter((r) => r.poate);
    // Pleacă primii care au răspuns; la demo, oamenii reali au prioritate față de colegii simulați.
    const ordine = [...pot.filter((r) => !r.simulat), ...pot.filter((r) => r.simulat)];
    return { ...g, pot: pot.length, nuPot: ale.length - pot.length, alesi: ordine.slice(0, g.cati) };
  });
  const suma = (f: (g: (typeof grupuri)[number]) => number) => grupuri.reduce((s, g) => s + f(g), 0);
  return {
    grupuri,
    ceruti: suma((g) => g.cati),
    intrebati: suma((g) => g.intrebati),
    pot: suma((g) => g.pot),
    nuPot: suma((g) => g.nuPot),
    alesi: grupuri.flatMap((g) => g.alesi),
  };
}

export function raspunde(c: Cerere, cine: Angajat, poate: boolean, la: number): Cerere {
  if (c.inchisa) return c;
  return {
    ...c,
    raspunsuri: [
      ...c.raspunsuri.filter((r) => r.id !== cine.id),
      { id: cine.id, nume: cine.nume, zona: cine.zona, poate, la, simulat: false },
    ],
  };
}

/** Adminul confirmă: cei aleși pleacă, iar cererea se închide. La promovare, ei nu devin angajații zonei. */
export function confirma(c: Cerere, personal: Personal, acum: number): { cerere: Cerere; personal: Personal } {
  const alesi = situatie(c, acum).alesi;
  const nou = { ...personal };
  const plecati = alesi.filter((r) => {
    if (nou[r.zona] === 0) return false;
    nou[r.zona]--;
    if (!c.promovare) nou[c.zona]++;
    return true;
  });
  return { cerere: { ...c, inchisa: { anulata: false, alesi: plecati.map((r) => r.id) } }, personal: nou };
}

/** Câți angajați din fiecare zonă sunt deja prinși în cereri deschise. */
export function rezervati(cereri: Cerere[]): Partial<Personal> {
  const r: Partial<Personal> = {};
  for (const c of cereri) if (!c.inchisa) for (const g of c.grupuri) r[g.de] = (r[g.de] ?? 0) + g.cati;
  return r;
}
