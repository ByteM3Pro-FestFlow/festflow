import type { ZonaId } from "./simulare";

export type Personal = Record<ZonaId, number>;

/** Cine e unde la început; provizoriu, staff-ul îl corectează din tabel. */
export const PERSONAL_INITIAL: Personal = { arena: 25, centrala: 9, promenada: 8, baruri: 5, comedie: 2 };

type Zona = { id: ZonaId; nume: string; necesar: number; incarcare: number; incarcareOra: number };
/** `cati` pleacă de aici; `inPlus` e tot surplusul zonei, care poate fi mai mare decât nevoia. */
type Mutare = { de: ZonaId; nume: string; cati: number; inPlus: number };
export type Nevoie = { zona: Zona; prezenti: number; lipsa: number; mutari: Mutare[]; neacoperit: number };

/** Zonele cu prea puțini angajați, cea mai plină întâi, și de unde pot veni ceilalți. */
export function nevoi(zone: Zona[], personal: Personal, rezervati: Partial<Personal> = {}): Nevoie[] {
  const surplus = zone
    .map((z) => ({ de: z.id, nume: z.nume, cati: personal[z.id] - (rezervati[z.id] ?? 0) - z.necesar }))
    .filter((s) => s.cati > 0)
    .sort((a, b) => b.cati - a.cati);
  const varf = (z: Zona) => Math.max(z.incarcare, z.incarcareOra);

  return zone
    .filter((z) => z.necesar > personal[z.id])
    .sort((a, b) => varf(b) - varf(a))
    .map((zona) => {
      const lipsa = zona.necesar - personal[zona.id];
      let neacoperit = lipsa;
      const mutari: Mutare[] = [];
      for (const s of surplus) {
        const cati = Math.min(s.cati, neacoperit);
        if (cati === 0) continue;
        mutari.push({ ...s, cati, inPlus: s.cati });
        s.cati -= cati;
        neacoperit -= cati;
      }
      return { zona, prezenti: personal[zona.id], lipsa, mutari, neacoperit };
    });
}
