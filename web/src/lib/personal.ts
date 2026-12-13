// REZERVĂ FĂRĂ SERVER. Personalul calculat în browser: necesarul pe zone din cifrele panoului și mutările între zone.
// Cu AGENT_UI=1 și panoul legat la un server care trimite tabloul operațional, „Unde e nevoie de oameni”, tabelul
// zonelor și echipa angajatului citesc personalul de pe server (`lib/agent/posturi.ts`) și nu folosesc nimic de aici.
// Rămâne pentru cazurile în care serverul nu dă personalul: flagul oprit, simularea locală fără server și un server
// fără endpoint-ul tabloului (404); acolo, panoul îl calculează singur și o spune lângă titlu. Promovarea zonelor
// (angajații fără zonă fixă, `MOBILI`) se sprijină tot pe el.
import { PROMENADA, type ZonaId } from "./harta";

export type Personal = Record<ZonaId, number>;

/** Angajații fără zonă fixă: din grupul lor se trimit oameni să promoveze o zonă. */
export const MOBILI = "fara-zona";

/** Cine e unde la început; provizoriu, staff-ul îl corectează din tabel. */
export const PERSONAL_INITIAL: Personal = {
  arena: 80,
  "scena-centrala": 13,
  beraria: 3,
  "sala-comedie": 1,
  "loc-joaca": 3,
  "parc-distractii": 2,
  "muzeul-planetelor": 6,
  "space-theatre": 1,
  "food-corner": 8,
  [PROMENADA]: 25,
  [MOBILI]: 10,
};

type Zona<N = number> = { id: ZonaId; nume: string; necesar: N; incarcare: number | null; incarcareOra: number | null };
/** `cati` pleacă de aici; `inPlus` e tot surplusul zonei, care poate fi mai mare decât nevoia. */
type Mutare = { de: ZonaId; nume: string; cati: number; inPlus: number };
export type Nevoie = { zona: Zona; prezenti: number; lipsa: number; mutari: Mutare[]; neacoperit: number };

/** Zonele cu prea puțini angajați, cea mai plină întâi, și de unde pot veni ceilalți. */
export function nevoi(toate: Zona<number | null>[], personal: Personal, rezervati: Partial<Personal> = {}): Nevoie[] {
  const zone = toate.filter((z): z is Zona => z.necesar !== null);
  const surplus = zone
    .map((z) => ({ de: z.id, nume: z.nume, cati: personal[z.id] - (rezervati[z.id] ?? 0) - z.necesar }))
    .filter((s) => s.cati > 0)
    .sort((a, b) => b.cati - a.cati);
  const varf = (z: Zona) => Math.max(z.incarcare ?? 0, z.incarcareOra ?? 0);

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
