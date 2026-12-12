// Ce are de făcut un angajat acum: unde este, ce a fost întrebat și ce i s-a confirmat.
import { type Angajat, type Cerere, inMisiune } from "./cereri";
import { PROMENADA, ZONE, type ZonaId } from "./harta";
import { MOBILI } from "./personal";

export const numeZona = (id: ZonaId) => (id === MOBILI ? "Fără zonă fixă" : (ZONE.find((z) => z.id === id)?.nume ?? id));

/** Zona în care stă angajatul cât promovează: cererea îi ține doar numele. */
export const locPromovare = (c: Cerere): ZonaId | null =>
  c.promovare ? (ZONE.find((z) => z.nume === c.promovare?.numeLoc)?.id ?? PROMENADA) : null;

export function tura(cont: Angajat, cereri: Cerere[]) {
  // După o mutare confirmată, angajatul ține de zona nouă. Cine nu are zonă fixă rămâne fără.
  const zona = cereri.reduce((z, c) => (!c.promovare && c.inchisa?.alesi.includes(cont.id) ? c.zona : z), cont.zona);
  const ocupat = cereri.some((c) => inMisiune(c) && c.inchisa?.alesi.includes(cont.id));
  const ultima = cereri.findLast((c) => c.inchisa && c.raspunsuri.some((r) => r.id === cont.id && r.poate));
  return {
    eu: { ...cont, zona },
    zona,
    mobil: zona === MOBILI,
    /** Pe teren, într-o misiune de promovare: nu mai primește alte întrebări până se încheie. */
    ocupat,
    deschise: cereri.filter((c) => !ocupat && !c.inchisa && c.grupuri.some((g) => g.de === zona)),
    /** Ultima cerere închisă la care a spus că poate, cu zona din care a răspuns. */
    ultima: ultima && { cerere: ultima, ales: ultima.inchisa!.alesi.includes(cont.id), dinZona: ultima.raspunsuri.find((r) => r.id === cont.id)!.zona },
  };
}

export type Tura = ReturnType<typeof tura>;
