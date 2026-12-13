// Textele benzii cu scorul simulatorului. Cifrele se arată cum sunt: fără câștigători, fără săgeți, fără „mai bine”.
import { textDurata, textFaraDate, textMinuteOm, textNumar, textProcent, textVizitatori } from "./text.ts";
import type { Scor, TreiScoruri } from "./tipuri";

type Masura = { eticheta: string; text: (s: Scor) => string };

const ACOPERIRE: Masura = { eticheta: "Acoperire medie", text: (s) => textProcent(s.acoperireMedie) };
const NEACOPERITE: Masura = { eticheta: "Minute-om neacoperite", text: (s) => textMinuteOm(s.minuteNeacoperite) };
const ASTEPTARE: Masura = { eticheta: "Cea mai lungă așteptare la poartă", text: (s) => textDurata(s.asteptareMaxSec) };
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

/** Scorul este ultimul primit: tabloul operațional nu mai vine. */
export const SCOR_VECHI = "date vechi: simulatorul nu mai trimite tabloul operațional";

/**
 * Mesajul de arătat în locul scorului, sau `null` când există un scor. `faraDate` este motivul pentru care serverul nu
 * a dat tabloul operațional; atunci nu se spune că simulatorul nu a trimis scorul, fiindcă nu se știe.
 */
export const arataScor = (t: TreiScoruri | null, faraDate?: string): string | null =>
  faraDate !== undefined ? textFaraDate("Scorul simulatorului", faraDate) : t?.acum ? null : FARA_SCOR;

export type Referinta = { nume: "doar dispecer" | "fără dispecer"; valoare: string };

export type Celula = {
  eticheta: string;
  acum: string;
  /** Numele rulării și valoarea ei, separat, ca rândul să se poată rupe între ele; `null` fără rulări de referință. */
  referinte: [Referinta, Referinta] | null;
};

/** Cele patru cifre din banda strânsă. `null` cât nu există un scor. */
export function celule(t: TreiScoruri | null): Celula[] | null {
  if (!t?.acum) return null;
  const { acum, referinte } = t;
  return [ACOPERIRE, NEACOPERITE, ASTEPTARE, PIERDUTE].map((m) => ({
    eticheta: m.eticheta,
    acum: m.text(acum),
    referinte: referinte
      ? [
          { nume: "doar dispecer", valoare: m.text(referinte.doarDispecer) },
          { nume: "fără dispecer", valoare: m.text(referinte.faraDispecer) },
        ]
      : null,
  }));
}

/**
 * Desparte „1.234.567 min-om” în număr și unitate, ca pe un rând îngust unitatea să treacă sub număr întreagă, nu
 * ruptă la cratimă. Celelalte texte rămân întregi.
 */
export function valoareSiUnitate(text: string): [string, string | null] {
  const m = /^(.+) (min-om)$/.exec(text);
  return m ? [m[1], m[2]] : [text, null];
}

/** Coloanele tabelului: rularea de acum și, dacă există, cele două de referință. */
export const COLOANE = (t: TreiScoruri): string[] => (t.referinte ? ["Rularea de acum", "Doar dispecer", "Fără dispecer"] : ["Rularea de acum"]);

/** Cele unsprezece rânduri ale tabelului, cu câte o valoare pe coloană. `null` cât nu există un scor. */
export function randuri(t: TreiScoruri | null): { eticheta: string; valori: string[] }[] | null {
  if (!t?.acum) return null;
  const rulari = t.referinte ? [t.acum, t.referinte.doarDispecer, t.referinte.faraDispecer] : [t.acum];
  return TOATE.map((m) => ({ eticheta: m.eticheta, valori: rulari.map(m.text) }));
}
