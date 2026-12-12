// Engagement-ul unei zone: minutele petrecute în ea de toți vizitatorii, ca parte din minutele
// petrecute în toate locurile cu acces liber. Raportarea la restul publicului contează: când pleacă
// toată lumea la un concert, nicio zonă nu „scade” doar din cauza asta.
import { FEREASTRA, LOC_LIBER, MIN_TELEFOANE, PRAG_SCADERE, REFERINTA } from "./engagement-server";
import { PROMENADA, ZONE, type ZonaId } from "./harta";
import { SCALARE, type Telefon } from "./simulare";

// Fereastra și pragurile sunt aceleași ca la calculul din cifrele serverului, în engagement-server.ts.
const ZONA_PLINA = 0.6;
const PIERDUTI_PE_ANGAJAT = 100;

const LIBERE = ZONE.filter((z) => !z.bilet);

/** Câți oameni au fost în medie în fiecare zonă cu acces liber, în intervalul dat. */
function medii(lista: Telefon[], de: number, pana: number) {
  const minute = new Map<ZonaId, number>(LIBERE.map((z) => [z.id, 0]));
  for (const p of lista) {
    if (p.soseste >= pana || p.pleaca <= de) continue;
    for (const e of p.etape) {
      if (e.de >= pana) break;
      const inZona = minute.get(e.zona);
      if (e.pana > de && inZona !== undefined) minute.set(e.zona, inZona + Math.min(pana, e.pana) - Math.max(de, e.de));
    }
  }
  const total = [...minute.values()].reduce((s, m) => s + m, 0);
  return { total: total / (pana - de), zona: (id: ZonaId) => (minute.get(id) ?? 0) / (pana - de) };
}

export type Engagement = { zona: ZonaId; nume: string; schimbare: number; pierduti: number };

/**
 * Schimbarea din ultimele 30 de minute față de ora dinainte, pentru zonele cu destui oameni ca să fie măsurate.
 * La o misiune, `fataDe` e ora cererii: altfel, după o oră, zona ar părea revenită doar fiindcă și referința e slabă.
 */
export function engagement(lista: Telefon[], t: number, fataDe = t): Engagement[] {
  if (fataDe < FEREASTRA + REFERINTA || t < fataDe) return [];
  const acum = medii(lista, t - FEREASTRA, t);
  const inainte = medii(lista, fataDe - FEREASTRA - REFERINTA, fataDe - FEREASTRA);
  if (acum.total === 0 || inainte.total === 0) return [];
  return LIBERE.filter((z) => z.id !== PROMENADA && inainte.zona(z.id) >= MIN_TELEFOANE).map((z) => {
    const asteptat = (inainte.zona(z.id) / inainte.total) * acum.total;
    return {
      zona: z.id,
      nume: z.nume,
      schimbare: acum.zona(z.id) / asteptat - 1,
      // Estimare, deci rotunjită la zeci.
      pierduti: Math.max(0, Math.round(((asteptat - acum.zona(z.id)) * SCALARE) / 10) * 10),
    };
  });
}

type StareZona = { id: ZonaId; nume: string; bilet: boolean; incarcare: number | null; incarcareOra: number | null };
export type Promovare = Engagement & { loc: ZonaId; numeLoc: string; angajati: number };

/** Zonele de promovat, cu scăderea cea mai mare întâi, și locul în care angajații găsesc oamenii. */
export function dePromovat(masurate: Engagement[], zone: StareZona[]): Promovare[] {
  const varf = (z: StareZona) => Math.max(z.incarcare ?? 0, z.incarcareOra ?? 0);
  return masurate
    .filter((e) => {
      const z = zone.find((x) => x.id === e.zona);
      // O zonă care e oricum plină nu are nevoie de mai mulți oameni.
      return z && e.schimbare <= -PRAG_SCADERE && varf(z) < LOC_LIBER;
    })
    .sort((a, b) => a.schimbare - b.schimbare)
    .map((e) => cuLoc(e, zone));
}

/** Locul în care angajații găsesc oamenii și câți să plece: unul la 100 de oameni pierduți, între doi și patru. */
export function cuLoc(e: Engagement, zone: StareZona[]): Promovare {
  const plina = zone
    .filter((z) => !z.bilet && z.id !== e.zona && (z.incarcare ?? 0) >= ZONA_PLINA)
    .sort((a, b) => (b.incarcare ?? 0) - (a.incarcare ?? 0))[0];
  const loc = plina ?? zone.find((z) => z.id === PROMENADA)!;
  return {
    ...e,
    loc: loc.id,
    numeLoc: loc.nume,
    angajati: Math.min(4, Math.max(2, Math.ceil(e.pierduti / PIERDUTI_PE_ANGAJAT))),
  };
}
