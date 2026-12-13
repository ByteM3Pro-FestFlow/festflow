// Numere în română, pentru tot panoul: cu punct la mii („1.500”) și cu „de” unde îl cere limba. Pur, fără React și
// fără importuri, ca să-l poată folosi și codul din pagina principală, și secțiunea „Agent”, și testele.

/** Un număr cu punct la mii; unul negativ primește semnul minus adevărat (U+2212), nu cratima; −0 este 0. */
export const numar = (n: number) => `${n < 0 ? "−" : ""}${Math.abs(n).toLocaleString("ro-RO")}`;

/**
 * „de” între număr și substantiv: de la 20 în sus, când ultimele două cifre sunt 00 sau între 20 și 99
 * (20 de angajați, 101 angajați, 119 angajați, 120 de angajați). 1 cere singularul.
 */
export const cuDe = (n: number) => {
  const rest = Math.abs(n) % 100;
  return Math.abs(n) >= 20 && (rest === 0 || rest >= 20);
};

/** „1 angajat”, „2 angajați”, „20 de angajați”, „1.500 de angajați”; cu semn: „−1 angajat”, „−2 angajați”. */
export function plural(n: number, unu: string, multi: string): string {
  const x = numar(n);
  if (Math.abs(n) === 1) return `${x} ${unu}`;
  return cuDe(n) ? `${x} de ${multi}` : `${x} ${multi}`;
}
