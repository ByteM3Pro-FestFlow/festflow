// Textele benzii cu scorul simulatorului. Cifrele se arată cum sunt: fără câștigători, fără săgeți, fără „mai bine”.
import { textDurata, textMinuteOm, textNumar, textProcent, textSecunde, textVizitatori } from "./text.ts";
import type { Scor, TreiScoruri } from "./tipuri";

type Masura = { eticheta: string; text: (s: Scor) => string };

const ACOPERIRE: Masura = { eticheta: "Acoperire medie", text: (s) => textProcent(s.acoperireMedie) };
const NEACOPERITE: Masura = { eticheta: "Minute-om neacoperite", text: (s) => textMinuteOm(s.minuteNeacoperite) };
const ASTEPTARE: Masura = { eticheta: "Cea mai lungă așteptare la poartă", text: (s) => textSecunde(s.asteptareMaxSec) };
const PIERDUTE: Masura = { eticheta: "Incidente pierdute", text: (s) => textNumar(s.incidentePierdute) };

/** Toate cifrele scorului, în ordinea tabelului. Vizitatorii (serviți, au renunțat, au intrat) nu se arată sub 10. */
const TOATE: Masura[] = [
  ACOPERIRE,
  NEACOPERITE,
  ASTEPTARE,
  { eticheta: "Minute-om la cozile porților", text: (s) => textMinuteOm(s.minuteCoadaPorti) },
  { eticheta: "Incidente rezolvate", text: (s) => textNumar(s.incidenteRezolvate) },
  PIERDUTE,
  { eticheta: "Răspuns mediu la incident", text: (s) => textDurata(s.raspunsMediuSec) },
  { eticheta: "Serviți la standuri", text: (s) => textVizitatori(s.serviti) },
  { eticheta: "Au renunțat la coadă", text: (s) => textVizitatori(s.renuntari) },
  { eticheta: "Au intrat", text: (s) => textVizitatori(s.intrati) },
  { eticheta: "Mutări de angajați", text: (s) => textNumar(s.mutari) },
];

export const ETICHETE = TOATE.map((m) => m.eticheta);

export const FARA_SCOR = "Simulatorul nu a trimis încă un scor.";

/** Mesajul de arătat în locul scorului, sau `null` când există un scor. */
export const arataScor = (t: TreiScoruri | null): string | null => (t?.acum ? null : FARA_SCOR);

export type Celula = {
  eticheta: string;
  acum: string;
  /** „doar dispecer 86%”, „fără dispecer 71%”; `null` fără rulări de referință. */
  referinte: [string, string] | null;
};

/** Cele patru cifre din banda strânsă. `null` cât nu există un scor. */
export function celule(t: TreiScoruri | null): Celula[] | null {
  if (!t?.acum) return null;
  const { acum, referinte } = t;
  return [ACOPERIRE, NEACOPERITE, ASTEPTARE, PIERDUTE].map((m) => ({
    eticheta: m.eticheta,
    acum: m.text(acum),
    referinte: referinte ? [`doar dispecer ${m.text(referinte.doarDispecer)}`, `fără dispecer ${m.text(referinte.faraDispecer)}`] : null,
  }));
}

/** Coloanele tabelului: rularea de acum și, dacă există, cele două de referință. */
export const COLOANE = (t: TreiScoruri): string[] => (t.referinte ? ["Cu agent", "Doar dispecer", "Fără dispecer"] : ["Cu agent"]);

/** Cele unsprezece rânduri ale tabelului, cu câte o valoare pe coloană. `null` cât nu există un scor. */
export function randuri(t: TreiScoruri | null): { eticheta: string; valori: string[] }[] | null {
  if (!t?.acum) return null;
  const rulari = t.referinte ? [t.acum, t.referinte.doarDispecer, t.referinte.faraDispecer] : [t.acum];
  return TOATE.map((m) => ({ eticheta: m.eticheta, valori: rulari.map(m.text) }));
}
