// Cererile care contează acum pe ecran. Cererile către echipă (redistribuire și promovare) pornesc din calculul
// panoului (`lib/personal.ts`), deci sunt rezerva fără server. Cu AGENT_UI=1, ele există pentru ecran doar când panoul
// știe sigur că e pe rezervă: serverul nu are tabloul operațional (404) sau nu e server. Cât se caută serverul, cât se
// citește personalul, cât vine de pe server și cât nu mai vine, cererile deschise nu se arată, nu se numără lângă
// „Acum”, nu aduc angajatul pe „Acum” și nu vibrează. Nu se șterge nimic: pe rezervă reapar. O cerere deja închisă
// (confirmată, anulată sau o misiune în curs) rămâne: e ceva ce s-a hotărât, nu o întrebare care așteaptă.
// Fără importuri de cod, ca testele să-l ruleze.
import type { Cerere } from "./cereri";

/** Felul vederii personalului (`VederePersonal["fel"]` din `lib/agent/posturi.ts`); lipsește cât se caută serverul. */
type FelPersonal = "se_citeste" | "server" | "fara_date" | "panou" | "local";

/** `agent`: AGENT_UI=1. Fără el, cererile contează ca azi, de la prima randare. */
export const inRezerva = (agent: boolean, fel: FelPersonal | undefined) => !agent || fel === "panou" || fel === "local";

/** `rezerva`: din `inRezerva`. Altfel rămân doar cererile închise. */
export const cereriAcum = (cereri: Cerere[], rezerva: boolean): Cerere[] => (rezerva ? cereri : cereri.filter((c) => c.inchisa));

/** Câte cereri deschise așteaptă adminul, din lista de mai sus. */
export const deschiseAdmin = (cereri: Cerere[]) => cereri.filter((c) => !c.inchisa).length;

/**
 * Ce cereri deschise a arătat deja acest tab angajatului. Mulțimea doar crește: o cerere ascunsă (personalul vine de pe
 * server) nu iese din ea, deci când reapare nu mai aduce angajatul pe „Acum” și nu mai vibrează. `sari`: a apărut o
 * cerere nevăzută; `vibreaza`: una dintre ele nu are încă răspunsul lui. Fără nimic nou, aceeași mulțime.
 */
export function vede(vazute: ReadonlySet<number>, deschise: Cerere[], eu: string) {
  const noi = deschise.filter((c) => !vazute.has(c.id));
  if (noi.length === 0) return { vazute, sari: false, vibreaza: false };
  return {
    vazute: new Set([...vazute, ...noi.map((c) => c.id)]) as ReadonlySet<number>,
    sari: true,
    vibreaza: noi.some((c) => !c.raspunsuri.some((r) => r.id === eu)),
  };
}
