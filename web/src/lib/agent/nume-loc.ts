// Numele locurilor din harta comună, pentru o comandă din contract care numește doar id-ul unui loc.
import { PORTI, PUNCTE_INTERES, ZONE } from "../harta";
import type { NumeLoc } from "./din-api";

const NUME = new Map<string, string>([
  ...PORTI.map((p) => [`poarta:${p.id}`, p.nume] as const),
  ...ZONE.map((z) => [`zona:${z.id}`, z.nume] as const),
  ...PUNCTE_INTERES.map((p) => [`stand:${p.id}`, p.nume] as const),
]);

export const numeLoc: NumeLoc = (fel, id) => NUME.get(`${fel}:${id}`);
