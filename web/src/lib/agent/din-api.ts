// Răspunsurile API-ului (contracts/openapi.yaml, etichetele `operatiuni` și `agent`) devin modelul de vedere din
// `tipuri.ts`. Este singurul loc care știe numele câmpurilor din contract. Pur și fără secrete: rulează pe serverul
// Next.js pentru citiri și în browser pentru mesajele fluxului live.
//
// Reguli:
// - Nicio cifră nu se calculează aici: lipsa de angajați, necesarul, așteptarea și scorul vin cum le trimite serverul.
//   Timpul rămas până expiră o propunere îl socotește pagina, din momentul expirării și ceasul serii (`flux.ts`).
// - O valoare nouă într-o listă închisă (o stare, o unitate, un fel de declanșator) nu aruncă: devine un text neutru.
// - Un obiect care nu are forma contractului întoarce `{ ok: false }`, nu un obiect pe jumătate umplut.
import type { components } from "../api/schema";
import { oraLocala } from "../ora.ts";
import { UNITATE_LIPSA } from "./cuvinte.ts";
import { idValid, textRegulaCurat } from "./rute.ts";
import type {
  Actiune,
  CeasSerii,
  Cifra,
  Decizie,
  Dovada,
  Loc,
  ModAgent,
  PoartaPersonal,
  Post,
  PosturiServer,
  RandRezultat,
  Regula,
  Rezerva,
  Rezultat,
  RolAngajat,
  Scor,
  StareActiune,
  StareAgent,
  Treapta,
  TreiScoruri,
} from "./tipuri";

type S = components["schemas"];

/** Rezultatul unei transformări: valoarea, sau de ce datele nu au forma contractului. */
export type Mapat<T> = { ok: true; valoare: T } | { ok: false; eroare: string };
/** Numele unui loc din harta comună, când serverul nu îl trimite. */
export type NumeLoc = (fel: Loc["fel"], id: string) => string | undefined;
export type Context = { numeLoc?: NumeLoc };

const bun = <T>(valoare: T): Mapat<T> => ({ ok: true, valoare });
const gresit = <T>(eroare: string): Mapat<T> => ({ ok: false, eroare });

// --- Verificări de formă -----------------------------------------------------------------------------------------

type J = Record<string, unknown>;
const obiect = (x: unknown): x is J => typeof x === "object" && x !== null && !Array.isArray(x);
const text = (x: unknown): x is string => typeof x === "string";
const numar = (x: unknown): x is number => typeof x === "number" && Number.isFinite(x);
const moment = (x: unknown): x is string => text(x) && !Number.isNaN(Date.parse(x));
const lista = (x: unknown): x is unknown[] => Array.isArray(x);
/** Un câmp opțional: lipsește, e `null` sau are tipul cerut. */
const optional = (x: unknown, f: (y: unknown) => boolean) => x === undefined || x === null || f(x);

const ora = (ts: string) => oraLocala(Date.parse(ts));

// --- Texte și liste închise ----------------------------------------------------------------------------------------

export const MOD_DIN_API: Record<S["AgentMode"], ModAgent> = { off: "oprit", supervised: "supravegheat", autonomous: "autonom" };
export const MOD_SPRE_API: Record<ModAgent, S["AgentMode"]> = { oprit: "off", supravegheat: "supervised", autonom: "autonomous" };

const STARI: Record<S["ActionStatus"], StareActiune> = {
  proposed: "propusa",
  executing: "in_executie",
  applied: "aplicata",
  undoing: "in_anulare",
  undone: "anulata",
  refused: "refuzata",
  failed: "esuata",
  rejected: "respinsa",
  expired: "expirata",
};

const TREPTE: Record<S["ActionAutonomy"], Treapta> = { automatic: "automata", needs_acceptance: "cu_accept" };

/** Unitățile contractului în cuvintele pe care le formatează `flux.ts`. `count` este un număr fără unitate. */
const UNITATI: Record<NonNullable<S["Evidence"]["unit"]>, string | undefined> = {
  people: "oameni",
  staff: "angajați",
  lanes: "culoare",
  seconds: "s",
  ratio: "raport",
  count: undefined,
};

const SURSE: Record<S["EvidenceSource"], string> = {
  occupancy: "Ocuparea zonelor",
  arrivals: "Prognoza sosirilor",
  approach: "Zonele de apropiere",
  forecast: "Prognoza pe artist",
  queues: "Senzorii de coadă",
  sensors: "Senzorii de la intrări",
  operations: "Tabloul operațional",
  gate_staffing: "Necesarul pe porți",
  lineup: "Programul serii",
  data_quality: "Calitatea datelor",
};
export const SURSA_NECUNOSCUTA = "Altă sursă a serverului";

const LOCURI: Record<S["PlaceKind"], Loc["fel"]> = { gate: "poarta", zone: "zona", path: "alee", poi: "stand", incident: "incident" };

const PROBLEME: Record<S["ProblemKind"], string> = {
  zone_near_capacity: "Zonă aproape plină",
  zone_over_capacity: "Zonă peste capacitate",
  stand_queue: "Coadă lungă la un stand",
  gate_understaffed: "Lipsesc angajați la poartă",
  incident_understaffed: "Incident cu prea puțini oameni",
  incident_deadline: "Incident aproape de termen",
  forecast_peak: "Vârf prognozat în 20 de minute",
  stale_data: "O sursă de date tace",
};

const din = <K extends string, V>(tabel: Record<K, V>, cheie: unknown): V | undefined =>
  text(cheie) && Object.hasOwn(tabel, cheie) ? tabel[cheie as K] : undefined;

export const STARE_NECUNOSCUTA_AGENT = "Starea agentului nu este cunoscută de panou";

// --- Ceasul --------------------------------------------------------------------------------------------------------

/** `GET /v1/clock` și mesajul `clock` din fluxul live. */
export function ceasDinApi(x: unknown): Mapat<CeasSerii> {
  if (!obiect(x) || !moment(x.now) || !numar(x.speed) || typeof x.running !== "boolean") return gresit("ceasul nu are forma contractului");
  return bun({ acumMs: Date.parse(x.now), viteza: x.speed, merge: x.running });
}

// --- Starea agentului ----------------------------------------------------------------------------------------------

/** `AgentState`: modul ales de om și ce face agentul de fapt. */
export function stareAgentDinApi(x: unknown): Mapat<{ mod: ModAgent; stare: StareAgent }> {
  if (!obiect(x) || !text(x.mode) || !text(x.status) || typeof x.available !== "boolean") return gresit("starea agentului nu are forma contractului");
  const mod = din(MOD_DIN_API, x.mode);
  if (!mod) return bun({ mod: "oprit", stare: { fel: "indisponibil", text: `modul „${x.mode}” nu este cunoscut de panou.` } });
  if (!x.available) return bun({ mod, stare: { fel: "indisponibil", text: "agentul nu este configurat pe server." } });
  switch (x.status) {
    case "running":
      return bun({ mod, stare: { fel: "activ" } });
    case "off":
      return bun({ mod, stare: { fel: "oprit" } });
    case "paused": {
      const motiv = obiect(x.paused_reason) ? x.paused_reason : null;
      const cod = motiv && text(motiv.code) ? motiv.code : null;
      const mesaj = motiv && text(motiv.message) && motiv.message.trim() ? motiv.message : "serverul nu a spus de ce";
      // Contractul nu dă ora serii la care a început pauza (`updated_at` este pe ceasul real), deci `din` lipsește.
      return bun({ mod, stare: { fel: "pauza", motiv: cod === "model_unavailable" ? "api" : "necunoscut", text: mesaj } });
    }
    default:
      return bun({ mod, stare: { fel: "pauza", motiv: "necunoscut", text: STARE_NECUNOSCUTA_AGENT } });
  }
}

// --- Cifre ---------------------------------------------------------------------------------------------------------

/**
 * O estimare despre oameni: ascunsă sub 10 telefoane, lipsă fără `people`. Regula datelor se aplică închis la eroare:
 * doar `hidden: false` lasă cifra să treacă; `hidden` lipsă sau de alt tip (de exemplu textul "true") o ascunde.
 */
function cifraEstimare(e: unknown): Cifra {
  if (!obiect(e)) return { fel: "lipsa" };
  if (e.hidden !== false) return { fel: "ascuns" };
  return numar(e.people) ? { fel: "valoare", n: e.people } : { fel: "lipsa" };
}

const cifraValoare = (v: unknown): Cifra => (numar(v) ? { fel: "valoare", n: v } : { fel: "lipsa" });

// --- Locuri --------------------------------------------------------------------------------------------------------

/** Toate locurile cu nume dintr-o decizie, ca o comandă care numește doar id-ul să primească numele. */
function numeDinDecizie(d: J): Map<string, string> {
  const nume = new Map<string, string>();
  const adauga = (p: unknown) => {
    if (obiect(p) && text(p.kind) && text(p.id) && text(p.name) && p.name.trim()) nume.set(`${p.kind}:${p.id}`, p.name);
  };
  if (obiect(d.trigger)) adauga(d.trigger.place);
  for (const e of lista(d.evidence) ? d.evidence : []) if (obiect(e)) adauga(e.place);
  if (obiect(d.outcome) && lista(d.outcome.figures)) for (const f of d.outcome.figures) if (obiect(f)) adauga(f.place);
  return nume;
}

function loc(kind: unknown, id: unknown, nume: Map<string, string>, numeLoc?: NumeLoc): Loc | null {
  const fel = din(LOCURI, kind);
  if (!fel || !text(id)) return null;
  return { fel, id, nume: nume.get(`${kind}:${id}`) ?? numeLoc?.(fel, id) ?? id };
}

/** Locul spre care merge o acțiune; `null` pentru o acțiune fără loc (eliberarea, dispecerul) sau necunoscută. */
function locActiune(a: J, nume: Map<string, string>, numeLoc?: NumeLoc): Loc | null {
  const ref = (p: unknown) => (obiect(p) ? loc(p.kind, p.id, nume, numeLoc) : null);
  switch (a.kind) {
    case "move_staff":
      return ref(a.to);
    case "notify_visitors":
      return ref(a.target);
    case "set_gate_lanes":
    case "set_gate_open":
      return loc("gate", a.gate_id, nume, numeLoc);
    case "set_stand_servers":
    case "set_stand_open":
      return loc("poi", a.poi_id, nume, numeLoc);
    case "set_zone_closed":
      return loc("zone", a.zone_id, nume, numeLoc);
    case "set_path_closed":
      return loc("path", a.path_id, nume, numeLoc);
    default:
      return null;
  }
}

// --- Decizii -------------------------------------------------------------------------------------------------------

const esteDovada = (e: unknown): e is J => obiect(e) && text(e.metric) && text(e.label) && text(e.source) && moment(e.as_of);
const esteActiune = (a: unknown): a is J =>
  obiect(a) && text(a.id) && obiect(a.action) && text(a.action.kind) && text(a.summary) && text(a.autonomy) && text(a.status) && typeof a.undoable === "boolean";
const esteCifraRezultat = (f: unknown): f is J => obiect(f) && text(f.metric) && text(f.label) && text(f.source);

/** Unitatea arătată omului: lipsa de angajați (`gate.gap`) are unitatea ei, ca un număr negativ să se scrie „în plus”. */
const unitateCifra = (x: J): string | undefined =>
  x.metric === "gate.gap" && x.unit === "staff" ? UNITATE_LIPSA : din(UNITATI, x.unit);

function dovada(e: J): Dovada {
  // O cifră despre vizitatori vine ca `estimate`; una operațională, ca `value`. Dacă ar veni amândouă, câștigă estimarea:
  // e mai prudent să ascunzi o cifră operațională decât să arăți un grup mic de oameni.
  const vizitatori = e.estimate !== undefined && e.estimate !== null;
  const unitate = unitateCifra(e);
  return {
    eticheta: e.label as string,
    cifra: vizitatori ? cifraEstimare(e.estimate) : cifraValoare(e.value),
    ...(unitate !== undefined && { unitate }),
    laOra: ora(e.as_of as string),
    sursa: din(SURSE, e.source) ?? SURSA_NECUNOSCUTA,
    vizitatori,
  };
}

function randRezultat(f: J): RandRezultat {
  const are = (x: unknown) => x !== undefined && x !== null;
  const vizitatori = are(f.before_estimate) || are(f.after_estimate);
  const unitate = unitateCifra(f);
  const maiBine = f.better === "lower" ? "scade" : f.better === "higher" ? "creste" : undefined;
  return {
    eticheta: f.label as string,
    inainte: are(f.before_estimate) ? cifraEstimare(f.before_estimate) : cifraValoare(f.before),
    dupa: are(f.after_estimate) ? cifraEstimare(f.after_estimate) : cifraValoare(f.after),
    ...(unitate !== undefined && { unitate }),
    ...(maiBine && { maiBine }),
    vizitatori,
  };
}

/** Motivul unui refuz, cu cine l-a dat. Respingerea omului și expirarea nu au motiv: le spune starea. */
function motivRefuz(r: unknown): string | undefined {
  if (!obiect(r) || !text(r.message) || !r.message.trim()) return undefined;
  const mesaj = r.message.trim().replace(/[.!]$/, "");
  if (r.by === "guardrail") return `${mesaj} (limitele din cod)`;
  if (r.by === "simulator") return `${mesaj} (simulatorul)`;
  return mesaj;
}

function actiune(a: J, nume: Map<string, string>, ctx: Context): Actiune {
  const comanda = a.action as J;
  const stare = din(STARI, a.status) ?? "necunoscuta";
  const locul = locActiune(comanda, nume, ctx.numeLoc);
  const rezultat: Actiune = {
    id: a.id as string,
    fel: comanda.kind as string,
    text: a.summary as string,
    treapta: din(TREPTE, a.autonomy) ?? "cu_accept",
    stare,
    loc: locul,
    sePoateAnula: a.undoable === true,
  };
  if (stare === "propusa" && moment(a.expires_at)) rezultat.expiraLaMs = Date.parse(a.expires_at);
  if (stare === "refuzata") {
    const motiv = motivRefuz(a.refusal);
    if (motiv) rezultat.motivRefuz = motiv;
  }
  if ((stare === "aplicata" || stare === "in_anulare" || stare === "anulata") && moment(a.applied_at)) rezultat.aplicataLa = ora(a.applied_at);
  if (stare === "aplicata" && obiect(a.undo_refusal) && text(a.undo_refusal.message) && a.undo_refusal.message.trim())
    rezultat.anulareRefuzata = a.undo_refusal.message.trim();
  // `n` este un număr întreg pozitiv de angajați (ca în `lib/agent/harta.ts`); altfel mutarea rămâne fără `mutare`.
  if (comanda.kind === "move_staff" && numar(comanda.count) && Number.isInteger(comanda.count) && comanda.count > 0 && locul) {
    const deLa = obiect(comanda.from) ? loc(comanda.from.kind, comanda.from.id, nume, ctx.numeLoc) : null;
    rezultat.mutare = { n: comanda.count, deLa, la: locul };
  }
  return rezultat;
}

function declansator(t: J): string {
  const locul = obiect(t.place) && text(t.place.name) && t.place.name.trim() ? ` · ${t.place.name}` : "";
  switch (t.kind) {
    case "problem":
      return `${din(PROBLEME, t.problem_kind) ?? "Problemă găsită de detector"}${locul}`;
    case "incident":
      return `Incident nou${locul}`;
    case "heartbeat":
      return "Verificarea de la 10 minute";
    default:
      return `Alt declanșator${locul}`;
  }
}

/** `Decision`, întreagă, cum vine din listă, dintr-o comandă sau din fluxul live. */
export function decizieDinApi(x: unknown, ctx: Context): Mapat<Decizie> {
  if (
    !obiect(x) ||
    !text(x.id) ||
    !numar(x.revision) ||
    !text(x.kind) ||
    !obiect(x.trigger) ||
    !text(x.summary) ||
    !text(x.reasoning) ||
    !lista(x.evidence) ||
    !x.evidence.every(esteDovada) ||
    !lista(x.actions) ||
    !x.actions.every(esteActiune) ||
    !moment(x.decided_at) ||
    typeof x.simulated !== "boolean" ||
    !optional(x.question, text) ||
    !optional(x.outcome, (o) => obiect(o) && moment(o.measured_at) && lista(o.figures) && o.figures.every(esteCifraRezultat))
  )
    return gresit("decizia nu are forma contractului");
  const nume = numeDinDecizie(x);
  const actiuni = x.actions.map((a) => actiune(a, nume, ctx));
  // Un fel nou de decizie se arată după ce are: cu acțiuni, ca o decizie cu acțiuni; fără, ca una fără acțiune.
  const fel: Decizie["fel"] =
    x.kind === "action" ? "actiune" : x.kind === "no_action" ? "fara_actiune" : x.kind === "question" ? "intrebare" : actiuni.length > 0 ? "actiune" : "fara_actiune";
  const o = obiect(x.outcome) ? x.outcome : null;
  const rezultat: Rezultat | null = o ? { masuratLa: ora(o.measured_at as string), randuri: (o.figures as J[]).map(randRezultat) } : null;
  return bun({
    id: x.id,
    laOra: ora(x.decided_at),
    declansator: declansator(x.trigger),
    rezumat: x.summary,
    motiv: x.reasoning,
    dovezi: x.evidence.map(dovada),
    actiuni,
    rezultat,
    simulat: x.simulated,
    fel,
    ...(fel === "intrebare" && text(x.question) && { intrebare: x.question }),
    revizie: x.revision,
    moment: Date.parse(x.decided_at),
  });
}

/**
 * `DecisionList`. O decizie care nu are forma contractului se lasă deoparte și se numără, ca una stricată să nu ascundă
 * restul fluxului; o listă care nu are forma contractului este o eroare.
 */
export function deciziiDinApi(x: unknown, ctx: Context): Mapat<{ decizii: Decizie[]; revizie: number; simulat: boolean; necitite: string[] }> {
  if (!obiect(x) || !numar(x.revision) || !lista(x.decisions) || typeof x.simulated !== "boolean") return gresit("lista deciziilor nu are forma contractului");
  const decizii: Decizie[] = [];
  const necitite: string[] = [];
  x.decisions.forEach((d, i) => {
    const m = decizieDinApi(d, ctx);
    if (m.ok) decizii.push(m.valoare);
    else necitite.push(idNecitit(d, `?${i}`));
  });
  return bun({ decizii, revizie: x.revision, simulat: x.simulated, necitite });
}

/** Id-ul unei decizii care nu are forma contractului, când îl are; altfel `rezerva`. */
const idNecitit = (d: unknown, rezerva: string) => (obiect(d) && text(d.id) && d.id ? d.id : rezerva);

// --- Porți ---------------------------------------------------------------------------------------------------------

/**
 * `GateStaffing`, cu vârsta tabloului operațional din `Operations` când se știe. La `operations_status: no_data`,
 * cifrele care depind de tablou lipsesc din rânduri și rămân `null`: cardul scrie „fără date”, nu zero.
 */
export function portiDinApi(x: unknown, operatiuni: unknown, numeLoc?: NumeLoc): Mapat<{ porti: PoartaPersonal[]; simulat: boolean }> {
  if (!obiect(x) || !moment(x.as_of) || !lista(x.gates) || typeof x.simulated !== "boolean") return gresit("necesarul pe porți nu are forma contractului");
  if (!x.gates.every((g) => obiect(g) && text(g.gate_id) && text(g.zone_id) && lista(g.inputs))) return gresit("o poartă nu are forma contractului");
  const invechit = x.operations_status === "no_data";
  const varsta = obiect(operatiuni) && numar(operatiuni.age_seconds) ? operatiuni.age_seconds : null;
  const laOra = ora(x.as_of);
  const sursaSosiri = x.arrivals_source;
  const nr = (v: unknown) => (numar(v) ? v : null);
  const porti = (x.gates as J[]).map((g): PoartaPersonal => {
    const intrari = g.inputs as unknown[];
    // Sosirile au intrat în calcul doar cu `arrivals`; altfel poarta (din interior, sau cu sosirile ascunse) se
    // calculează din intrările și coada măsurate.
    const sursa: PoartaPersonal["sursa"] = !intrari.includes("arrivals")
      ? "intrari"
      : intrari.includes("approach_zones") || sursaSosiri === "approach_zones"
        ? "zone_apropiere"
        : "impartire";
    return {
      id: g.gate_id as string,
      nume: text(g.name) && g.name.trim() ? g.name : (numeLoc?.("poarta", g.gate_id as string) ?? (g.gate_id as string)),
      deschisa: typeof g.open === "boolean" ? g.open : null,
      sosescIn15: g.arriving_15m === undefined || g.arriving_15m === null ? { fel: "lipsa" } : cifraEstimare(g.arriving_15m),
      coada: nr(g.queue),
      asteptareSec: nr(g.wait_seconds),
      necesari: nr(g.staff_needed),
      prezenti: nr(g.staff_present),
      peDrum: nr(g.staff_en_route),
      lipsa: nr(g.gap),
      sursa,
      laOra,
      vechimeSec: varsta,
      invechit,
    };
  });
  return bun({ porti, simulat: x.simulated });
}

// --- Scorul simulatorului ------------------------------------------------------------------------------------------

const esteTotal = (t: unknown): t is J =>
  obiect(t) &&
  numar(t.coverage_mean) &&
  numar(t.uncovered_staff_minutes) &&
  numar(t.max_gate_wait_seconds) &&
  numar(t.incidents_resolved) &&
  numar(t.incidents_failed) &&
  numar(t.moves);

/**
 * Totalurile unei rulări. Toate câmpurile au `minimum: 0` în contract: o valoare negativă este o eroare a datelor și
 * devine `null` („–”) aici, nu în textele comune, care arată cifrele cu semn ca atare.
 */
function scor(t: J): Scor {
  const nr = (v: unknown) => (numar(v) && v >= 0 ? v + 0 : null);
  return {
    acoperireMedie: nr(t.coverage_mean),
    minuteNeacoperite: nr(t.uncovered_staff_minutes),
    asteptareMaxSec: nr(t.max_gate_wait_seconds),
    minuteCoadaPorti: nr(t.gate_queue_person_minutes),
    incidenteRezolvate: nr(t.incidents_resolved),
    incidentePierdute: nr(t.incidents_failed),
    raspunsMediuSec: nr(t.mean_response_seconds),
    serviti: nr(t.stand_served),
    renuntari: nr(t.stand_abandoned),
    intrati: nr(t.entered),
    mutari: nr(t.moves),
  };
}

/**
 * `Operations.score`: rularea de acum (`live`) și cele două de referință. `null` cât simulatorul nu a trimis un scor.
 * La `status: no_data` scorul este ultimul primit și se marchează vechi. `now` (starea din clipa tabloului) nu are loc
 * în modelul de vedere: banda arată doar totalurile, care se pot pune lângă rulările de referință.
 */
export function scorDinApi(x: unknown): Mapat<{ scor: TreiScoruri | null; simulat: boolean }> {
  if (!obiect(x) || !text(x.status) || typeof x.simulated !== "boolean") return gresit("tabloul operațional nu are forma contractului");
  const s = x.score;
  if (s === undefined || s === null) return bun({ scor: null, simulat: x.simulated });
  if (!obiect(s) || !esteTotal(s.live)) return gresit("scorul nu are forma contractului");
  const b = obiect(s.baselines) && esteTotal(s.baselines.no_dispatcher) && esteTotal(s.baselines.dispatcher_only) ? s.baselines : null;
  return bun({
    scor: {
      laOra: moment(x.as_of) ? ora(x.as_of) : "–",
      acum: scor(s.live),
      referinte: b ? { faraDispecer: scor(b.no_dispatcher as J), doarDispecer: scor(b.dispatcher_only as J) } : null,
      vechi: x.status === "no_data",
    },
    simulat: x.simulated,
  });
}

// --- Personalul din tabloul operațional ----------------------------------------------------------------------------

const ROLURI: Record<S["StaffRole"], RolAngajat> = { gate: "poarta", security: "paza", medical: "medical" };
/** Un rol pe care panoul nu îl cunoaște încă rămâne, ca „alt rol”: angajații lui tot se numără. */
const rol = (r: unknown): RolAngajat => din(ROLURI, r) ?? "alt";

/** Cel mai mare număr de angajați pe care panoul îl crede: peste el, rândul e o eroare a datelor. */
export const MAX_ANGAJATI = 100_000;
/** Un număr de angajați: întreg, între 0 și `MAX_ANGAJATI`. */
const angajati = (x: unknown): x is number => numar(x) && Number.isInteger(x) && x >= 0 && x <= MAX_ANGAJATI;
/** Un text opțional al serverului: lipsă, `null` sau gol înseamnă că nu e. */
const textOptional = (x: unknown): string | undefined => (text(x) && x.trim() ? x : undefined);

/** `PostStaffing`; `null` când rândul nu are forma contractului sau locul nu poate fi numit. */
function post(p: unknown, numeLoc?: NumeLoc): Post | null {
  if (
    !obiect(p) ||
    !obiect(p.place) ||
    !text(p.place.kind) ||
    !text(p.place.id) ||
    !angajati(p.required) ||
    !angajati(p.present) ||
    !angajati(p.en_route) ||
    !angajati(p.pinned) ||
    !angajati(p.shortfall) ||
    !numar(p.severity) ||
    p.severity < 0 ||
    p.severity > 1 ||
    !optional(p.label, text) ||
    !optional(p.detail, text) ||
    !optional(p.since, moment) ||
    !lista(p.staff) ||
    !p.staff.every((r) => obiect(r) && text(r.role) && angajati(r.present) && angajati(r.en_route))
  )
    return null;
  const fel = din(LOCURI, p.place.kind);
  const numeServer = textOptional(p.place.name);
  const eticheta = textOptional(p.label);
  // Un fel de loc nou rămâne doar dacă serverul îi dă un nume: altfel pagina n-ar avea ce scrie pe card.
  const nume = fel ? (numeServer ?? numeLoc?.(fel, p.place.id) ?? p.place.id) : (numeServer ?? eticheta);
  if (nume === undefined) return null;
  const detaliu = textOptional(p.detail);
  return {
    loc: { fel: fel ?? "necunoscut", id: p.place.id, nume },
    ...(eticheta !== undefined && { eticheta }),
    necesar: p.required,
    prezenti: p.present,
    peDrum: p.en_route,
    fixati: p.pinned,
    lipsa: p.shortfall,
    gravitate: p.severity,
    ...(moment(p.since) && { deLaMs: Date.parse(p.since) }),
    ...(detaliu !== undefined && { detaliu }),
    peRoluri: (p.staff as J[]).map((r) => ({ rol: rol(r.role), cati: (r.present as number) + (r.en_route as number) })),
  };
}

/** `StaffPool`; `null` când rândul nu are forma contractului. */
function rezerva(r: unknown): Rezerva | null {
  if (!obiect(r) || !text(r.role) || !angajati(r.total) || !angajati(r.free) || !angajati(r.pinned)) return null;
  return { rol: rol(r.role), total: r.total, liberi: r.free, fixati: r.pinned };
}

/**
 * Personalul din `Operations`: posturile și rezerva pe roluri. Un rând care nu are forma contractului se lasă deoparte
 * și se numără, ca la decizii. Doar câmpurile de mai sus trec: un câmp în plus (de exemplu un număr de vizitatori) nu
 * ajunge în browser. `status` altul decât `ok` înseamnă că tabloul nu mai vine: „fără date”, cu vârsta lui în minute.
 */
export function posturiDinApi(x: unknown, numeLoc?: NumeLoc): Mapat<PosturiServer> {
  if (!obiect(x) || !text(x.status) || typeof x.simulated !== "boolean" || !lista(x.posts) || !lista(x.staff_pool))
    return gresit("tabloul operațional nu are forma contractului");
  let necitite = 0;
  const posturi: Post[] = [];
  for (const p of x.posts) {
    const m = post(p, numeLoc);
    if (m) posturi.push(m);
    else necitite++;
  }
  const rezerve: Rezerva[] = [];
  for (const r of x.staff_pool) {
    const m = rezerva(r);
    if (m) rezerve.push(m);
    else necitite++;
  }
  const varsta = numar(x.age_seconds) && x.age_seconds >= 0 ? x.age_seconds : null;
  return bun({
    // Statusul se citește închis la eroare: doar `ok` lasă cifrele să se vadă.
    // `aSosit`: serverul are un tablou (`as_of` dat), chiar dacă nu spune cât de vechi e; un `as_of` care nu e o oră
    // tot spune că a sosit ceva, iar textul devine „e vechi”.
    stare:
      x.status === "ok"
        ? { fel: "ok" }
        : { fel: "fara_date", minute: varsta === null ? null : Math.max(1, Math.floor(varsta / 60)), aSosit: x.as_of !== undefined && x.as_of !== null },
    laMs: moment(x.as_of) ? Date.parse(x.as_of) : null,
    simulat: x.simulated,
    posturi,
    rezerva: rezerve,
    necitite,
  });
}

// --- Regulile ------------------------------------------------------------------------------------------------------

/**
 * O regulă de arătat: id-ul un UUID (altfel nu ajunge nici în browser, nici într-o cale spre server) și un text care,
 * curățat (`textRegulaCurat`: fără caractere de control și de format, cu o literă sau o cifră), are 1..280 de caractere.
 */
const esteRegula = (p: unknown): p is J => obiect(p) && idValid(p.id) && textRegulaCurat(p.text) !== null && moment(p.created_at);
/** `source` din contract: `chat` (propusă în chat, confirmată de om), `human` (scrisă în panou); altceva, necunoscut. */
const SURSE_REGULA: Record<string, Regula["sursa"]> = { chat: "chat", human: "panou" };
const regula = (p: J): Regula => ({
  id: p.id as string,
  text: textRegulaCurat(p.text) as string,
  sursa: typeof p.source === "string" && Object.hasOwn(SURSE_REGULA, p.source) ? SURSE_REGULA[p.source] : null,
});

/** `PolicyList`, în ordinea în care au fost adăugate. O regulă care nu are forma contractului se aruncă, restul rămân. */
export function reguliDinApi(x: unknown): Mapat<Regula[]> {
  if (!obiect(x) || !lista(x.policies)) return gresit("regulile nu au forma contractului");
  return bun(x.policies.filter(esteRegula).map(regula));
}

/** O singură `Policy`: răspunsul lui `addPolicy`. */
export function regulaDinApi(x: unknown): Mapat<Regula> {
  return esteRegula(x) ? bun(regula(x)) : gresit("regula nu are forma contractului");
}

// --- Fluxul live ---------------------------------------------------------------------------------------------------

export type MesajAgent =
  | { fel: "decizie"; decizie: Decizie }
  /** O decizie care nu are forma contractului: pagina o numără, nu o arată. */
  | { fel: "decizie_necitita"; id: string | null }
  | { fel: "agent"; mod: ModAgent; stare: StareAgent }
  /** `golite`: seara a fost luată de la capăt, deciziile s-au șters. `porti`, `scor`, `posturi`: de recitit. */
  | { fel: "operatiuni"; golite: boolean; porti: boolean; scor: boolean; posturi: boolean }
  | { fel: "ceas"; ceas: CeasSerii };

/** Numele mesajelor din fluxul live care privesc secțiunea „Agent”. */
export const MESAJE_AGENT = ["decision", "agent", "operations_updated", "clock"] as const;

/**
 * Un mesaj din fluxul live. `null` pentru un mesaj care nu privește agentul sau nu are forma contractului: fluxul
 * merge mai departe, iar următoarea citire completă pune pagina la zi. O decizie stricată se numără (`decizie_necitita`).
 */
export function mesajDinApi(nume: string, date: unknown, ctx: Context): MesajAgent | null {
  switch (nume) {
    case "decision": {
      const m = decizieDinApi(date, ctx);
      if (m.ok) return { fel: "decizie", decizie: m.valoare };
      const id = idNecitit(date, "");
      return { fel: "decizie_necitita", id: id || null };
    }
    case "agent": {
      const m = stareAgentDinApi(date);
      return m.ok ? { fel: "agent", ...m.valoare } : null;
    }
    case "operations_updated": {
      if (!obiect(date) || !lista(date.topics)) return null;
      const t = date.topics;
      const op = t.includes("operations");
      return { fel: "operatiuni", golite: t.includes("decisions"), porti: t.includes("gate_staffing") || op, scor: op, posturi: op };
    }
    case "clock": {
      const m = ceasDinApi(date);
      return m.ok ? { fel: "ceas", ceas: m.valoare } : null;
    }
    default:
      return null;
  }
}
