// Cuvintele cu număr ale agentului, fără textele fluxului: le folosește și harta, care se încarcă și cu secțiunea
// „Agent” oprită, deci modulul rămâne mic și nu importă nimic.

/**
 * Un număr cu semn, cu punct la mii: un număr negativ primește semnul minus adevărat (U+2212), nu cratima; −0 este 0.
 * Contractul are cifre care pot fi negative (`GateStaffingRow.gap` la angajați în plus, `Evidence.value`, cifrele
 * rezultatului), deci un număr negativ finit se arată ca oricare altul.
 */
export const numarCuSemn = (n: number) => `${n < 0 ? "−" : ""}${Math.abs(n).toLocaleString("ro-RO")}`;

// Numere în română: „1 angajat”, „2 angajați”, „20 de angajați”. „de” vine de la 20 în sus, când ultimele două cifre
// sunt 00 sau între 20 și 99 (101 angajați, 120 de angajați).
const cuDe = (n: number) => {
  const rest = Math.abs(n) % 100;
  return Math.abs(n) >= 20 && (rest === 0 || rest >= 20);
};

/** „1 angajat”, „2 angajați”, „20 de angajați”; cu semn: „−1 angajat”, „−2 angajați”. */
export function plural(n: number, unu: string, multi: string): string {
  const numar = numarCuSemn(n);
  if (Math.abs(n) === 1) return `${numar} ${unu}`;
  return cuDe(n) ? `${numar} de ${multi}` : `${numar} ${multi}`;
}

/** „1 angajat”, „3 angajați”, „20 de angajați”. */
export const textAngajati = (n: number) => plural(n, "angajat", "angajați");
