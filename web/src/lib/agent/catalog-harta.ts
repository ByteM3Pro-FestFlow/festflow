// Harta panoului, în forma de care are nevoie `harta.ts` din secțiunea „Agent”.
import { PORTI, PUNCTE_INTERES, ZONE, elemente } from "@/lib/harta";
import type { CatalogHarta } from "./harta.ts";

export const CATALOG_HARTA: CatalogHarta = {
  porti: PORTI,
  // Promenada nu are contur, etichetă sau evidențiere pe hartă, deci nu se poate arăta.
  zone: ZONE.filter((z) => z.capacitate !== null),
  puncte: PUNCTE_INTERES,
  alei: elemente("path").map((a) => ({ id: a.properties.id })),
};
