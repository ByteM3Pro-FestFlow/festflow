// Bara modului din secțiunea „Agent”: ce spune starea agentului, ce înseamnă fiecare mod și comutatorul dintre ele.
// Comutatorul și ștergerea unei reguli sunt mașini de stări mici: un eveniment care nu se potrivește întoarce același
// obiect, deci componenta vede din `nou === vechi` că un clic nu a avut efect și nu trimite nimic.
// Cu extensie: testele rulează fișierul direct în Node, fără bundler.
import { MODURI } from "./text.ts";
import type { ModAgent, StareAgent } from "./tipuri";

/** Un motiv venit din date devine o propoziție: primește punct doar dacă nu are deja. */
const propozitie = (text: string) => (/[.!?…]$/.test(text.trim()) ? text.trim() : `${text.trim()}.`);

/** Ce face agentul acum, în cuvinte. */
export function textStare(s: StareAgent): string {
  switch (s.fel) {
    case "activ":
      return "Agentul lucrează";
    case "oprit":
      return "Agent oprit";
    case "pauza":
      return `Agent în pauză${s.din ? ` de la ${s.din}` : ""}: ${propozitie(s.text)} Dispecerul lucrează mai departe.`;
    case "indisponibil":
      return `Agent indisponibil: ${s.text}`;
    case "necitit":
      return "Se citește starea agentului…";
  }
}

const EXPLICATII: Record<ModAgent, string> = {
  oprit: "Agentul nu hotărăște nimic. Dispecerul lucrează singur.",
  supravegheat: "Fiecare acțiune așteaptă acceptul tău.",
  autonom: "Mutările interne se aplică singure. Ce ajunge la vizitatori și închiderile așteaptă acceptul tău.",
};

/** Ce înseamnă modul, într-o propoziție pentru omul care îl alege. */
export const explicatie = (mod: ModAgent) => EXPLICATII[mod];

/** Sub comutatorul modului, când serverul panoului nu are `CONTROL_PIN`. */
export const TEXT_FARA_PIN = "Fără PIN: oricine are adresa panoului poate da comenzi agentului.";

export const CONFIRMARE_AUTONOM = "Agentul va aplica singur mutările interne. Treci pe Autonom?";

/** Doar mai multă autonomie cere confirmare; oprirea sau supravegherea merg dintr-un clic. */
export const cereConfirmare = (deLa: ModAgent, la: ModAgent) => la === "autonom" && deLa !== "autonom";

// --- Comutatorul modului ---

export type Comutator = {
  /** Modul confirmat de server. */
  ales: ModAgent;
  /** Modul cerut, cât serverul nu a răspuns. */
  inZbor: ModAgent | null;
  /** Modul care așteaptă confirmarea omului. */
  deConfirmat: ModAgent | null;
  eroare: string | null;
};

export type EvComutator =
  | { fel: "cere"; mod: ModAgent }
  | { fel: "confirma" }
  | { fel: "renunta" }
  | { fel: "reusit" }
  | { fel: "esuat"; mesaj: string }
  /** Omul a renunțat în fereastra PIN-ului: comutatorul revine la modul de dinainte, fără mesaj. */
  | { fel: "anulat" }
  /** Modul din date s-a schimbat (de exemplu, din alt tab). */
  | { fel: "din_date"; mod: ModAgent };

export const comutator = (ales: ModAgent): Comutator => ({ ales, inZbor: null, deConfirmat: null, eroare: null });

/** Modul arătat ca ales: ținta cât cererea e în zbor, altfel cel confirmat. */
export const modAfisat = (s: Comutator) => s.inZbor ?? s.ales;

/**
 * Rândul de sub comutator: explicația modului confirmat de server. Cât schimbarea e în zbor, comutatorul arată deja
 * ținta, dar modul nu s-a schimbat încă, deci rândul spune doar spre ce mod se trece.
 */
export function linieMod(s: Comutator): string {
  if (s.inZbor === null) return explicatie(s.ales);
  const nume = MODURI.find((m) => m.id === s.inZbor)?.nume ?? s.inZbor;
  return `Se trece la ${nume}…`;
}

export function pas(s: Comutator, ev: EvComutator, { indisponibil = false }: { indisponibil?: boolean } = {}): Comutator {
  switch (ev.fel) {
    case "cere":
      if (indisponibil || s.inZbor !== null || ev.mod === s.ales || ev.mod === s.deConfirmat) return s;
      if (cereConfirmare(s.ales, ev.mod)) return { ...s, deConfirmat: ev.mod, eroare: null };
      return { ...s, inZbor: ev.mod, deConfirmat: null, eroare: null };
    case "confirma":
      return s.deConfirmat === null || s.inZbor !== null ? s : { ...s, inZbor: s.deConfirmat, deConfirmat: null };
    case "renunta":
      return s.deConfirmat === null ? s : { ...s, deConfirmat: null };
    case "reusit":
      return s.inZbor === null ? s : comutator(s.inZbor);
    case "esuat":
      return s.inZbor === null ? s : { ...s, inZbor: null, eroare: ev.mesaj };
    case "anulat":
      return s.inZbor === null ? s : { ...s, inZbor: null, eroare: null };
    case "din_date":
      // Răspunsul cererii în zbor hotărăște; până atunci, datele nu mută comutatorul.
      if (s.inZbor !== null || ev.mod === s.ales) return s;
      return comutator(ev.mod);
  }
}

// --- Regulile permanente ---

/** Textele listei de reguli permanente. */
export const REGULI = {
  titlu: "Reguli permanente",
  descriere: "Agentul le respectă la fiecare decizie. Le adaugi din chat.",
  intrebare: "Ștergi regula?",
  gol: "Nicio regulă permanentă.",
};

/**
 * A doua linie a unei reguli: de unde vine, nu ora (ora adăugării e pe ceasul real și ar sta lângă orele serii).
 * O sursă necunoscută nu are a doua linie.
 */
export const textSursaRegula = (sursa: "chat" | "panou" | null): string | null =>
  sursa === "chat" ? "Adăugată din chat" : sursa === "panou" ? "Scrisă în panou" : null;

// Ștergerea unei reguli, pe rândul ei.

export type RandRegula = { faza: "linistit" | "intreaba" | "in_zbor"; eroare: string | null };
export type EvRegula = { fel: "cere" } | { fel: "renunta" } | { fel: "confirma" } | { fel: "esuat"; mesaj: string } | { fel: "anulat" };

export const RAND_LINISTIT: RandRegula = { faza: "linistit", eroare: null };

/** La reușită regula dispare din date, deci rândul nu mai are stare; aici rămân doar întrebarea, zborul și eșecul. */
export function pasRegula(r: RandRegula, ev: EvRegula): RandRegula {
  switch (ev.fel) {
    case "cere":
      return r.faza === "linistit" ? { faza: "intreaba", eroare: null } : r;
    case "renunta":
      return r.faza === "intreaba" ? RAND_LINISTIT : r;
    case "confirma":
      return r.faza === "intreaba" ? { faza: "in_zbor", eroare: null } : r;
    case "esuat":
      return r.faza === "in_zbor" ? { faza: "linistit", eroare: ev.mesaj } : r;
    case "anulat":
      return r.faza === "in_zbor" ? RAND_LINISTIT : r;
  }
}
