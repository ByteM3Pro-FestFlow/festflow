// Cum se schimbă tabloul agentului la o comandă a omului sau la un eveniment al agentului.
// Un eveniment care nu se potrivește (stare greșită, id necunoscut) întoarce același obiect, deci o livrare repetată
// nu schimbă nimic, iar cine apelează vede din `nou === vechi` că nu s-a întâmplat nimic.
import type { Actiune, Decizie, ModAgent, StareAgent, TablouAgent } from "./tipuri";

export type Eveniment =
  | { fel: "accepta"; decizieId: string }
  | { fel: "respinge"; decizieId: string }
  | { fel: "anuleaza"; decizieId: string }
  | { fel: "executata"; decizieId: string }
  | { fel: "anulata"; decizieId: string }
  | { fel: "anulare_refuzata"; decizieId: string; text: string }
  | { fel: "mod"; mod: ModAgent }
  | { fel: "sterge_regula"; id: string }
  | { fel: "decizie_noua"; decizie: Decizie };

/** Schimbă acțiunile unei decizii; `null` lasă acțiunea neatinsă. Fără nicio schimbare, întoarce tabloul primit. */
function inActiuni(t: TablouAgent, decizieId: string, f: (a: Actiune) => Actiune | null): TablouAgent {
  const i = t.decizii.findIndex((d) => d.id === decizieId);
  if (i < 0) return t;
  const d = t.decizii[i];
  let schimbat = false;
  const actiuni = d.actiuni.map((a) => {
    const noua = f(a);
    if (!noua) return a;
    schimbat = true;
    return noua;
  });
  if (!schimbat) return t;
  const decizii = [...t.decizii];
  decizii[i] = { ...d, actiuni };
  return { ...t, decizii };
}

/** Scoate câmpul care ține doar de propunere. */
const faraTermen = (a: Actiune): Actiune => {
  const b = { ...a };
  delete b.expiraInMin;
  return b;
};

/** Scoate motivul unei anulări refuzate mai demult: omul cere din nou. */
const faraRefuzAnulare = (a: Actiune): Actiune => {
  const b = { ...a };
  delete b.anulareRefuzata;
  return b;
};

function stareDupaMod(mod: ModAgent, stare: StareAgent): StareAgent {
  if (mod === "oprit") return stare.fel === "oprit" ? stare : { fel: "oprit" };
  return stare.fel === "activ" || stare.fel === "pauza" ? stare : { fel: "activ" };
}

export function aplica(t: TablouAgent, ev: Eveniment): TablouAgent {
  switch (ev.fel) {
    case "accepta":
      return inActiuni(t, ev.decizieId, (a) => (a.stare === "propusa" ? { ...faraTermen(a), stare: "in_executie" } : null));
    case "respinge":
      return inActiuni(t, ev.decizieId, (a) => (a.stare === "propusa" ? { ...faraTermen(a), stare: "respinsa" } : null));
    case "executata":
      return inActiuni(t, ev.decizieId, (a) =>
        a.stare === "in_executie" ? { ...a, stare: "aplicata", aplicataLa: t.oraSerii, sePoateAnula: true } : null,
      );
    case "anuleaza":
      return inActiuni(t, ev.decizieId, (a) => (a.stare === "aplicata" && a.sePoateAnula ? { ...faraRefuzAnulare(a), stare: "in_anulare" } : null));
    case "anulata":
      return inActiuni(t, ev.decizieId, (a) => (a.stare === "in_anulare" ? { ...a, stare: "anulata", sePoateAnula: false } : null));
    case "anulare_refuzata":
      return inActiuni(t, ev.decizieId, (a) => (a.stare === "in_anulare" ? { ...a, stare: "aplicata", anulareRefuzata: ev.text } : null));
    case "mod": {
      // Un agent neconfigurat pe server nu are mod de schimbat.
      if (t.stare.fel === "indisponibil" || t.stare.fel === "necitit") return t;
      const stare = stareDupaMod(ev.mod, t.stare);
      return ev.mod === t.mod && stare === t.stare ? t : { ...t, mod: ev.mod, stare };
    }
    case "sterge_regula": {
      const reguli = t.reguli.filter((r) => r.id !== ev.id);
      return reguli.length === t.reguli.length ? t : { ...t, reguli };
    }
    case "decizie_noua": {
      const i = t.decizii.findIndex((d) => d.id === ev.decizie.id);
      if (i < 0) return { ...t, decizii: [ev.decizie, ...t.decizii] };
      if (t.decizii[i] === ev.decizie) return t;
      const decizii = [...t.decizii];
      decizii[i] = ev.decizie;
      return { ...t, decizii };
    }
  }
}

/** Câte decizii așteaptă acceptul omului: cele cu cel puțin o acțiune propusă. */
export const asteaptaAccept = (t: TablouAgent): number =>
  t.decizii.filter((d) => d.actiuni.some((a) => a.stare === "propusa")).length;
