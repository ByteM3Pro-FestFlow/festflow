// Cum se schimbă tabloul agentului la o comandă a omului, la un mesaj al serverului sau la o citire nouă.
// Un eveniment care nu se potrivește (stare greșită, id necunoscut, o versiune mai veche) întoarce același obiect, deci
// o livrare repetată nu schimbă nimic, iar cine apelează vede din `nou === vechi` că nu s-a întâmplat nimic.
import { oraLocala } from "../ora.ts";
import type { Actiune, Decizie, InstantaneuAgent, ModAgent, ParteTablou, Regula, StareAgent, TablouAgent } from "./tipuri";

export type Eveniment =
  | { fel: "accepta"; decizieId: string }
  | { fel: "respinge"; decizieId: string }
  | { fel: "anuleaza"; decizieId: string }
  | { fel: "executata"; decizieId: string }
  | { fel: "anulata"; decizieId: string }
  | { fel: "anulare_refuzata"; decizieId: string; text: string }
  | { fel: "mod"; mod: ModAgent }
  | { fel: "sterge_regula"; id: string }
  /** O regulă salvată de om din chat: se adaugă la capăt, dacă lista nu o are deja. */
  | { fel: "regula_noua"; regula: Regula }
  /** O decizie nouă sau schimbată: din fluxul live, din răspunsul unei comenzi sau dintr-o punere la zi. */
  | { fel: "decizie_noua"; decizie: Decizie }
  /** Deciziile schimbate după o revizie, în ordinea reviziei. */
  | { fel: "decizii_dupa"; decizii: Decizie[] }
  /** Seara a fost luată de la capăt: deciziile s-au șters pe server. */
  | { fel: "decizii_golite" }
  | { fel: "stare_agent"; mod: ModAgent; stare: StareAgent }
  /** O citire a serverului, cu părțile cerute; fiecare parte reușită sau nu pe cont propriu. */
  | { fel: "instantaneu"; inst: InstantaneuAgent }
  /** Trece timpul serii: termenele propunerilor se pun la zi. */
  | { fel: "termene"; acumMs: number };

/** Tabloul înainte de prima citire: nimic arătat ca zero, agentul „necitit”. */
export const TABLOU_GOL: TablouAgent = {
  mod: "oprit",
  stare: { fel: "necitit" },
  decizii: [],
  porti: [],
  scor: null,
  reguli: [],
  oraSerii: "–",
  simulat: false,
  faraDate: {},
};

/** Versiunea `nou` înlocuiește `vechi` doar dacă nu e mai veche: o decizie fără revizie (date de test) înlocuiește oricum. */
const maiNoua = (nou: Decizie, vechi: Decizie) => nou.revizie === undefined || vechi.revizie === undefined || nou.revizie > vechi.revizie;

/** Pune o decizie la locul ei: cele mai noi întâi, după momentul deciziei; fără moment, sus. */
function insereaza(decizii: Decizie[], d: Decizie): Decizie[] {
  const i = d.moment === undefined ? 0 : decizii.findIndex((x) => x.moment === undefined || x.moment < d.moment!);
  const copie = [...decizii];
  copie.splice(i < 0 ? copie.length : i, 0, d);
  return copie;
}

function cuDecizie(t: TablouAgent, d: Decizie): TablouAgent {
  const i = t.decizii.findIndex((x) => x.id === d.id);
  if (i < 0) return { ...t, decizii: insereaza(t.decizii, d) };
  if (t.decizii[i] === d || !maiNoua(d, t.decizii[i])) return t;
  const decizii = [...t.decizii];
  decizii[i] = d;
  return { ...t, decizii };
}

/**
 * Deciziile după o citire completă a listei (cele mai noi 50, la revizia `revizie`): ale ei, plus cele locale sosite
 * între timp pe fluxul live, adică cu revizie mai mare. O decizie locală mai veche care nu e în listă a ieșit din
 * fereastră sau a fost ștearsă, deci pleacă; pentru aceeași decizie rămâne versiunea mai nouă.
 */
function dupaLista(local: Decizie[], lista: Decizie[], revizie: number): Decizie[] {
  const inLista = new Map(lista.map((d) => [d.id, d]));
  // Serverul le trimite deja cele mai noi întâi; ordinea se ține și dacă nu.
  const ordonata = lista.every((d) => d.moment !== undefined) ? [...lista].sort((a, b) => b.moment! - a.moment!) : lista;
  const decizii = ordonata.map((d) => {
    const l = local.find((x) => x.id === d.id);
    return l && l.revizie !== undefined && d.revizie !== undefined && l.revizie > d.revizie ? l : d;
  });
  let rezultat = decizii;
  for (const l of local) if (!inLista.has(l.id) && l.revizie !== undefined && l.revizie > revizie) rezultat = insereaza(rezultat, l);
  return rezultat;
}

const fara = (f: TablouAgent["faraDate"], parte: ParteTablou) => {
  if (!(parte in f)) return f;
  const copie = { ...f };
  delete copie[parte];
  return copie;
};

function dinInstantaneu(t: TablouAgent, inst: InstantaneuAgent): TablouAgent {
  let n: TablouAgent = { ...t };
  if (inst.ceas) n.oraSerii = oraLocala(inst.ceas.acumMs);
  if (inst.simulat !== null) n.simulat = inst.simulat;
  if (inst.agent) {
    if (inst.agent.ok) n = { ...n, mod: inst.agent.date.mod, stare: inst.agent.date.stare };
    else n.stare = { fel: "indisponibil", text: inst.agent.text };
  }
  if (inst.decizii) {
    n = inst.decizii.ok
      ? { ...n, decizii: dupaLista(n.decizii, inst.decizii.date.decizii, inst.decizii.date.revizie), faraDate: fara(n.faraDate, "decizii") }
      : { ...n, faraDate: { ...n.faraDate, decizii: inst.decizii.text } };
  }
  // O parte care nu a venit nu lasă pe ecran cifre vechi fără să spună: porțile și scorul se golesc și spun „fără date”.
  if (inst.porti)
    n = inst.porti.ok ? { ...n, porti: inst.porti.date, faraDate: fara(n.faraDate, "porti") } : { ...n, porti: [], faraDate: { ...n.faraDate, porti: inst.porti.text } };
  if (inst.scor)
    n = inst.scor.ok ? { ...n, scor: inst.scor.date, faraDate: fara(n.faraDate, "scor") } : { ...n, scor: null, faraDate: { ...n.faraDate, scor: inst.scor.text } };
  if (inst.reguli)
    n = inst.reguli.ok ? { ...n, reguli: inst.reguli.date, faraDate: fara(n.faraDate, "reguli") } : { ...n, faraDate: { ...n.faraDate, reguli: inst.reguli.text } };
  return n;
}

/** Minutele până la expirare ale propunerilor, din momentul expirării și ora serii de acum. */
function cuTermene(t: TablouAgent, acumMs: number): TablouAgent {
  let schimbat = false;
  const decizii = t.decizii.map((d) => {
    if (!d.actiuni.some((a) => a.stare === "propusa" && a.expiraLaMs !== undefined)) return d;
    const actiuni = d.actiuni.map((a) => {
      if (a.stare !== "propusa" || a.expiraLaMs === undefined) return a;
      const expiraInMin = (a.expiraLaMs - acumMs) / 60_000;
      if (expiraInMin === a.expiraInMin) return a;
      schimbat = true;
      return { ...a, expiraInMin };
    });
    return { ...d, actiuni };
  });
  return schimbat ? { ...t, decizii } : t;
}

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
    case "regula_noua":
      return t.reguli.some((r) => r.id === ev.regula.id) ? t : { ...t, reguli: [...t.reguli, ev.regula] };
    case "decizie_noua":
      return cuDecizie(t, ev.decizie);
    case "decizii_dupa":
      return ev.decizii.reduce(cuDecizie, t);
    case "decizii_golite":
      return t.decizii.length === 0 ? t : { ...t, decizii: [] };
    case "stare_agent":
      return ev.mod === t.mod && ev.stare === t.stare ? t : { ...t, mod: ev.mod, stare: ev.stare };
    case "instantaneu":
      return dinInstantaneu(t, ev.inst);
    case "termene":
      return cuTermene(t, ev.acumMs);
  }
}

/** Câte decizii așteaptă acceptul omului: cele cu cel puțin o acțiune propusă. */
export const asteaptaAccept = (t: TablouAgent): number =>
  t.decizii.filter((d) => d.actiuni.some((a) => a.stare === "propusa")).length;
