// Turul „seara agentului”: nu conduce seara, o povestește. Scenariul `seara-agent` își schimbă singur viteza și își aduce
// singur momentele (simulator/README.md, „Seara agentului”); turul doar schimbă textul de pe bară când ceasul serii trece
// de granițele momentelor din `hello.moments`. Totul de aici e pur, ca să se poată testa fără browser și fără simulator.
import { ora } from "./demo.ts";
import type { Comanda } from "./simulator";

export const SCENARIU_AGENT = "seara-agent";

/** Pornirea: seara de la 17:00, apoi ceasul fără viteză, ca viteza să rămână cea pusă de scenariu la 17:00 (240×). */
export const PORNIRE_AGENT: Comanda[] = [{ cmd: "restart", scenario: SCENARIU_AGENT }, { cmd: "clock", running: true }];
/** „Continuă”: ceasul merge mai departe la viteza pe care o are, deci la a scenariului. */
export const CONTINUA_AGENT: Comanda = { cmd: "clock", running: true };
/** „Pauză” și sfârșitul turului: ceasul stă, iar viteza rămâne neatinsă. */
export const OPRESTE_CEASUL: Comanda = { cmd: "clock", running: false };

/** Textul unui moment apare cu atâtea secunde simulate înainte de primul lui semn. */
export const INAINTE = 120;
/** Cât stă pe bară textul de încheiere, în secunde reale. */
export const INCHEIERE_TINE = 8;
/** Fără niciun moment folosibil (un simulator mai vechi), turul se încheie la ora la care se termină seara agentului. */
export const FINAL_FARA_MOMENTE = ora("00:30");

export const deschidere = (laOra: string) =>
  `Seara agentului: 6.000 de oameni din program, dispecerul automat pornit. Derulăm până la primul moment, la ${laOra}`;
/** Deschiderea fără ora primului moment: fără momente nu avem ce oră să spunem. */
export const DESCHIDERE_FARA_MOMENTE = "Seara agentului: 6.000 de oameni din program, dispecerul automat pornit.";
export const intre = (laOra: string) => `Seara merge mai repede până la următorul moment, la ${laOra}`;
export const INCHEIERE = "Seara agentului s-a încheiat. Ceasul stă, ca scorul să rămână pe ecran";

/** Textele momentelor, după `id`-ul din `hello.moments`. Spun doar ce face scenariul, nu ce a făcut agentul. */
export const TEXTE: Readonly<Record<string, string>> = {
  tren: "Un tren anunțat la 18:40 aduce 1.200 de oameni la Acces rapid Est între 19:00 și 19:07. E timp de pregătit poarta înainte să se formeze coada",
  poarta: "Acces rapid Vest se blochează 12 minute, cu 1.500 de oameni în fața lui. Coada ocolește și ajunge la Acces rapid Est în 8–14 minute",
  baruri: "Schimb de tură: două baruri din Nibiru Arena rămân cu câte un barman. Cozile trec de 10 minute, iar barurile din Berărie sunt libere",
  zona: "Muzeul Planetelor pierde public. Pe la 22:10 panoul îl trece la „Zone de promovat”",
  medical: "Nibiru Arena se umple înainte de A$AP Rocky și nu are niciun medic. La 23:00, o urgență cere doi",
  intarziere: "A$AP Rocky începe la 00:15 în loc de 00:00: prognoza concertului se mută",
};

/** Un moment folosibil: are text în panou și ore bune, în secunde simulate de la 17:00 (ca `ora`). */
export type Moment = { id: string; inceput: number; sfarsit: number };

const ORA = /^([01]\d|2[0-3]):[0-5]\d$/;

/** `start_t`/`end_t` din PROTOCOL.md; dacă lipsesc, `at`/`until` ca ore locale, cum sunt scrise în scenariu. */
function timp(secunde: unknown, text: unknown): number | null {
  if (typeof secunde === "number" && Number.isFinite(secunde) && secunde >= 0) return secunde;
  if (typeof text === "string" && ORA.test(text)) return ora(text);
  return null;
}

/**
 * Momentele din `hello.moments`, citite cu grijă: se păstrează doar cele cu text în panou, cu ambele ore bune și cu
 * sfârșitul după început; un `id` repetat contează o dată. Rezultatul e în ordinea orelor, oricum ar veni lista.
 */
export function citesteMomente(lista: unknown): Moment[] {
  if (!Array.isArray(lista)) return [];
  const bune: Moment[] = [];
  for (const m of lista) {
    if (!m || typeof m !== "object") continue;
    const { id, start_t, end_t, at, until } = m as Record<string, unknown>;
    if (typeof id !== "string" || !Object.hasOwn(TEXTE, id) || bune.some((b) => b.id === id)) continue;
    const inceput = timp(start_t, at);
    const sfarsit = timp(end_t, until);
    if (inceput === null || sfarsit === null || sfarsit <= inceput) continue;
    bune.push({ id, inceput, sfarsit });
  }
  return bune.sort((a, b) => a.inceput - b.inceput);
}

/** Ora serii din secunde simulate de la 17:00: „18:40”, „00:30”. */
export function oraSerii(t: number) {
  const minute = Math.floor(t / 60);
  const doua = (n: number) => String(n).padStart(2, "0");
  return `${doua((17 + Math.floor(minute / 60)) % 24)}:${doua(minute % 60)}`;
}

export type Legenda = {
  /** `deschidere`, id-ul momentului, `intre:<id-ul următorului>` sau `incheiere`. */
  cheie: string;
  text: string;
  /** Ora serii la care textul se schimbă; `null` după ultimul moment, când turul se încheie. */
  panaLa: number | null;
};

/** Ora la care turul se încheie: sfârșitul ultimului moment folosibil. */
export const finalul = (momente: Moment[]) => (momente.length ? momente[momente.length - 1].sfarsit : FINAL_FARA_MOMENTE);

/**
 * Ce text stă pe bară la ora serii `t`: deschiderea până cu două minute înainte de primul moment, fiecare moment de la
 * două minute înainte de `inceput` până la `sfarsit` (fără el), textul dintre momente în rest și încheierea după ultimul.
 * Momentele vin din `citesteMomente`, deci sunt deja în ordine.
 */
export function legenda(momente: Moment[], t: number): Legenda {
  if (momente.length === 0) {
    return t < FINAL_FARA_MOMENTE
      ? { cheie: "deschidere", text: DESCHIDERE_FARA_MOMENTE, panaLa: FINAL_FARA_MOMENTE }
      : { cheie: "incheiere", text: INCHEIERE, panaLa: null };
  }
  for (const [i, m] of momente.entries()) {
    if (t < m.inceput - INAINTE) {
      const laOra = oraSerii(m.inceput);
      return i === 0
        ? { cheie: "deschidere", text: deschidere(laOra), panaLa: m.inceput - INAINTE }
        : { cheie: `intre:${m.id}`, text: intre(laOra), panaLa: m.inceput - INAINTE };
    }
    if (t < m.sfarsit) return { cheie: m.id, text: TEXTE[m.id], panaLa: m.sfarsit };
  }
  return { cheie: "incheiere", text: INCHEIERE, panaLa: null };
}
