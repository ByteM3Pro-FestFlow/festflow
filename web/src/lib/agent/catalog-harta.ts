// Harta panoului, în forma de care are nevoie `harta.ts` din secțiunea „Agent”.
import { PORTI, PUNCTE_INTERES, ZONE, elemente } from "@/lib/harta";
import type { CatalogHarta } from "./harta.ts";

export const CATALOG_HARTA: CatalogHarta = {
  porti: PORTI,
  zone: ZONE,
  puncte: PUNCTE_INTERES,
  alei: elemente("path").map((a) => ({ id: a.properties.id })),
};
