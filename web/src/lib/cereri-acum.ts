// Cererile care contează acum pe ecran. Când personalul vine din tabloul operațional al serverului (AGENT_UI=1), mutările
// le propune agentul, deci cererile de redistribuire deschise, pornite din calculul panoului (`lib/personal.ts`), nu mai
// există pentru ecran: angajatul nu le vede și nu le poate răspunde, iar numărul de lângă „Acum” nu le numără. Nu se
// șterge nimic: dacă panoul se întoarce la calculul lui (server fără tablou sau fără server), ele reapar în blocul lui.
// O cerere deja închisă (confirmată sau anulată) rămâne: e ceva ce s-a hotărât, nu o întrebare care așteaptă. Cererile
// de promovare rămân mereu: nu au încă un echivalent pe server. Fără importuri de cod, ca testele să-l ruleze.
import type { Cerere } from "./cereri";

/** `personalDeLaServer`: personalul vine de pe server, se citește sau nu mai vine (nu calculul din panou). */
export const cereriAcum = (cereri: Cerere[], personalDeLaServer: boolean): Cerere[] =>
  personalDeLaServer ? cereri.filter((c) => c.promovare || c.inchisa) : cereri;

/** Câte cereri deschise așteaptă adminul, din lista de mai sus. */
export const deschiseAdmin = (cereri: Cerere[]) => cereri.filter((c) => !c.inchisa).length;
