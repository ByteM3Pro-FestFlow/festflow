// Cuvintele cu număr ale agentului, fără textele fluxului: le folosește și harta, care se încarcă și cu secțiunea
// „Agent” oprită, deci modulul rămâne mic și importă doar regula de numere a panoului (`lib/romana.ts`, fără importuri).
import { numar, plural } from "../romana.ts";

/**
 * Un număr cu semn, cu punct la mii: un număr negativ primește semnul minus adevărat (U+2212), nu cratima; −0 este 0.
 * Contractul are cifre care pot fi negative (`GateStaffingRow.gap` la angajați în plus, `Evidence.value`, cifrele
 * rezultatului), deci un număr negativ finit se arată ca oricare altul.
 */
export const numarCuSemn = numar;

// „1 angajat”, „2 angajați”, „20 de angajați”: regula stă în `lib/romana.ts`, comună cu restul panoului.
export { plural };

/** „1 angajat”, „3 angajați”, „20 de angajați”. */
export const textAngajati = (n: number) => plural(n, "angajat", "angajați");

/**
 * Unitatea unei lipse de angajați (`gate.gap` din contract): câți lipsesc; un număr negativ spune câți sunt în plus.
 * O pune `din-api.ts`, după cifra contractului, nu după eticheta ei; `flux.ts` o scrie „N angajați în plus”.
 */
export const UNITATE_LIPSA = "angajați lipsă";
