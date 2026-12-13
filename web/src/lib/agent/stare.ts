// Cum se schimbă tabloul agentului la o comandă a omului, la un mesaj al serverului sau la o citire nouă.
// Un eveniment care nu se potrivește (stare greșită, id necunoscut, o versiune mai veche) întoarce același obiect, deci
// o livrare repetată nu schimbă nimic, iar cine apelează vede din `nou === vechi` că nu s-a întâmplat nimic.
import { oraLocala } from "../ora.ts";
import type { Actiune, CeasSerii, Decizie, InstantaneuAgent, ModAgent, ParteTablou, Regula, StareAgent, TablouAgent } from "./tipuri";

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
  /** Deciziile schimbate după o revizie, în ordinea reviziei, și id-urile celor care nu au putut fi citite. */
  | { fel: "decizii_dupa"; decizii: Decizie[]; necitite?: string[] }
  /** O decizie din fluxul live care nu are forma contractului; `null` când nu are nici id. */
  | { fel: "decizie_necitita"; id: string | null }
  /** O comandă a primit 404: serverul nu mai are decizia. */
  | { fel: "decizie_negasita"; decizieId: string }
  /** Schimbarea modului pleacă (`mod`) sau a primit răspuns (`null`). */
  | { fel: "zbor_mod"; mod: ModAgent | null }
  /** Ștergerea unei reguli pleacă sau a primit răspuns. */
  | { fel: "zbor_regula"; id: string; inZbor: boolean }
  /** Seara a fost luată de la capăt: deciziile s-au șters pe server. */
  | { fel: "decizii_golite" }
  | { fel: "stare_agent"; mod: ModAgent; stare: StareAgent }
  /** O citire a serverului, cu părțile cerute; fiecare parte reușită sau nu pe cont propriu. */
  | { fel: "instantaneu"; inst: InstantaneuAgent }
  /** Ceasul serii, pus la zi: din fluxul live sau, o dată pe secundă, mers mai departe în pagină. */
  | { fel: "ceas"; ceas: CeasSerii };

/** Tabloul înainte de prima citire: nimic arătat ca zero, agentul „necitit”. */
export const TABLOU_GOL: TablouAgent = {
  mod: "oprit",
  stare: { fel: "necitit" },
  decizii: [],
  porti: [],
  scor: null,
  reguli: [],
  posturi: null,
  oraSerii: "–",
  ceas: null,
  simulat: false,
  faraDate: {},
  deciziiTaiate: false,
  necitite: [],
  modInZbor: null,
  reguliInZbor: [],
  cerePin: null,
};

/** Câte decizii ține pagina: cele mai noi. Lista de pe server poate fi mult mai lungă într-o seară lungă. */
export const MAX_DECIZII = 200;

/** Lista tăiată la cele mai noi `MAX_DECIZII`; `taiate` spune dacă a plecat ceva acum. */
const limitate = (decizii: Decizie[]) =>
  decizii.length > MAX_DECIZII ? { decizii: decizii.slice(0, MAX_DECIZII), taiate: true } : { decizii, taiate: false };

/** Scoate un id din lista celor necitite: a venit o versiune bună a deciziei. */
const faraNecitita = (t: TablouAgent, id: string): TablouAgent =>
  t.necitite.includes(id) ? { ...t, necitite: t.necitite.filter((x) => x !== id) } : t;

const cuNecitite = (t: TablouAgent, ids: string[]): TablouAgent => {
  const noi = ids.filter((id) => !t.necitite.includes(id));
  return noi.length === 0 ? t : { ...t, necitite: [...t.necitite, ...noi] };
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

function cuDecizie(t0: TablouAgent, d: Decizie): TablouAgent {
  const t = faraNecitita(t0, d.id);
  const i = t.decizii.findIndex((x) => x.id === d.id);
  if (i < 0) {
    const decizii = insereaza(t.decizii, d);
    if (decizii.length <= MAX_DECIZII) return { ...t, decizii };
    // Lista e plină: pleacă cea mai veche. Dacă cea mai veche e chiar aceasta, lista rămâne cum era.
    if (decizii.indexOf(d) >= MAX_DECIZII) return t.deciziiTaiate ? t : { ...t, deciziiTaiate: true };
    return { ...t, decizii: decizii.slice(0, MAX_DECIZII), deciziiTaiate: true };
  }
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
  if (inst.ceas) n = cuCeas(n, inst.ceas);
  if (inst.simulat !== null) n.simulat = inst.simulat;
  if (inst.cerePin !== undefined) n.cerePin = inst.cerePin;
  if (inst.agent) {
    if (inst.agent.ok) n = { ...n, mod: inst.agent.date.mod, stare: inst.agent.date.stare };
    else n.stare = { fel: "indisponibil", text: inst.agent.text };
  }
  if (inst.decizii) {
    if (inst.decizii.ok) {
      const { decizii, taiate } = limitate(dupaLista(n.decizii, inst.decizii.date.decizii, inst.decizii.date.revizie));
      n = { ...n, decizii, deciziiTaiate: taiate, necitite: inst.decizii.date.necitite, faraDate: fara(n.faraDate, "decizii") };
    } else n = { ...n, faraDate: { ...n.faraDate, decizii: inst.decizii.text } };
  }
  // O parte care nu a venit nu lasă pe ecran cifre vechi fără să spună: porțile și scorul se golesc și spun „fără date”.
  if (inst.porti)
    n = inst.porti.ok ? { ...n, porti: inst.porti.date, faraDate: fara(n.faraDate, "porti") } : { ...n, porti: [], faraDate: { ...n.faraDate, porti: inst.porti.text } };
  if (inst.scor)
    n = inst.scor.ok ? { ...n, scor: inst.scor.date, faraDate: fara(n.faraDate, "scor") } : { ...n, scor: null, faraDate: { ...n.faraDate, scor: inst.scor.text } };
  if (inst.reguli)
    n = inst.reguli.ok ? { ...n, reguli: inst.reguli.date, faraDate: fara(n.faraDate, "reguli") } : { ...n, faraDate: { ...n.faraDate, reguli: inst.reguli.text } };
  // Personalul: datele noi sau de ce lipsesc; o citire eșuată nu lasă pe ecran cifrele de dinainte.
  if (inst.posturi) n = { ...n, posturi: inst.posturi };
  return n;
}

/** Ceasul serii și ora din „seara la …”, din aceeași citire. Același ceas întoarce același tablou. */
function cuCeas(t: TablouAgent, c: CeasSerii): TablouAgent {
  const v = t.ceas;
  if (v && v.acumMs === c.acumMs && v.viteza === c.viteza && v.merge === c.merge) return t;
  return { ...t, ceas: c, oraSerii: oraLocala(c.acumMs) };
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
  delete b.expiraLaMs;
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
        // Dacă acțiunea se poate anula spune doar serverul (`undoable`): o notificare trimisă nu are inversă.
        a.stare === "in_executie" ? { ...a, stare: "aplicata", aplicataLa: t.oraSerii } : null,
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
      return cuNecitite(ev.decizii.reduce(cuDecizie, t), ev.necitite ?? []);
    case "decizie_necitita":
      return cuNecitite(t, [ev.id ?? "?"]);
    case "decizie_negasita": {
      const i = t.decizii.findIndex((d) => d.id === ev.decizieId);
      if (i < 0 || t.decizii[i].negasita) return t;
      const decizii = [...t.decizii];
      decizii[i] = { ...decizii[i], negasita: true };
      return { ...t, decizii };
    }
    case "zbor_mod":
      return t.modInZbor === ev.mod ? t : { ...t, modInZbor: ev.mod };
    case "zbor_regula": {
      const are = t.reguliInZbor.includes(ev.id);
      if (are === ev.inZbor) return t;
      return { ...t, reguliInZbor: ev.inZbor ? [...t.reguliInZbor, ev.id] : t.reguliInZbor.filter((x) => x !== ev.id) };
    }
    case "decizii_golite":
      return t.decizii.length === 0 && t.necitite.length === 0 && !t.deciziiTaiate ? t : { ...t, decizii: [], necitite: [], deciziiTaiate: false };
    case "stare_agent":
      return ev.mod === t.mod && ev.stare === t.stare ? t : { ...t, mod: ev.mod, stare: ev.stare };
    case "instantaneu":
      return dinInstantaneu(t, ev.inst);
    case "ceas":
      return cuCeas(t, ev.ceas);
  }
}

/** Câte decizii așteaptă acceptul omului: cele cu cel puțin o acțiune propusă, pe care serverul le mai are. */
export const asteaptaAccept = (t: TablouAgent): number =>
  t.decizii.filter((d) => !d.negasita && d.actiuni.some((a) => a.stare === "propusa")).length;
