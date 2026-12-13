// Personalul din tabloul operațional al serverului, cum îl arată panoul: ordinea cardurilor din „Unde e nevoie de
// oameni”, textele lor și cifrele pe zone pentru tabel și pentru echipa angajatului. Pur, fără React: nicio cifră nu se
// calculează aici, doar se aleg, se ordonează și se scriu cele trimise de server.
import { oraLocala } from "../ora.ts";
import { numar as numarCuSemn, plural } from "../romana.ts";
import type { Parte, Post, PosturiServer, Rezerva, RolAngajat } from "./tipuri";

/** Câte carduri arată blocul; restul se numără într-un rând. */
export const MAX_CARDURI = 8;

/** Posturile cărora le lipsesc oameni: cel mai grav întâi, apoi cel care așteaptă de mai mult timp, apoi după nume. */
export function deAcoperit(posturi: Post[]): Post[] {
  const de = (p: Post) => p.deLaMs ?? Infinity;
  return posturi
    .filter((p) => p.lipsa > 0)
    .sort((a, b) => b.gravitate - a.gravitate || de(a) - de(b) || a.loc.nume.localeCompare(b.loc.nume, "ro"));
}

/** Cardurile de arătat, cel mult `max`, și câte posturi rămân în afara lor. */
export function carduri(posturi: Post[], max = MAX_CARDURI): { carduri: Post[]; inca: number } {
  const toate = deAcoperit(posturi);
  return { carduri: toate.slice(0, max), inca: Math.max(0, toate.length - max) };
}

/** „Mai trebuie 1 angajat”, „Mai trebuie 20 de angajați”. */
export const textLipsa = (n: number) => `Mai trebuie ${plural(n, "angajat", "angajați")}`;
/** „1 este pe drum”, „3 sunt pe drum”. */
export const textPeDrum = (n: number) => (n === 1 ? "1 este pe drum" : `${numarCuSemn(n)} sunt pe drum`);
/** „1 trimis prin comandă”, „20 de trimiși prin comandă”. */
export const textFixati = (n: number) => `${plural(n, "trimis", "trimiși")} prin comandă`;
/** „și încă 1 loc”, „și încă 20 de locuri”. */
export const textInca = (n: number) => `și încă ${plural(n, "loc", "locuri")}`;
/** „de la 21:30”: de când e nevoie de oameni, pe ceasul serii. */
export const textDeLa = (ms: number) => `de la ${oraLocala(ms)}`;
/** Rândul de sub titlu: de unde vin cifrele și ora tabloului. */
export const textSursa = (laMs: number | null) =>
  `Din tabloul operațional al serverului${laMs === null ? "" : ` · ${oraLocala(laMs)}`}`;

export const TEXT_NICIUN_LOC = "Niciun loc nu are nevoie de oameni acum.";
export const TEXT_MUTARI = "Mutările le propune agentul.";
export const TEXT_SERVER_TACE = "Fără date: serverul nu răspunde.";

/** Ordinea rolurilor în rândul rezervei. */
const ORDINE_ROLURI: RolAngajat[] = ["paza", "poarta", "medical", "alt"];

/**
 * Câți angajați liberi are un rol, în două bucăți, ca cifra să poată fi colorată: „4” + „la pază”, „2” + „la porți”,
 * „1” + „medical”, „20” + „de medicali”, „3” + „cu alt rol”.
 */
function liberiDeRol(rol: RolAngajat, n: number): { n: string; rest: string } {
  const cifra = numarCuSemn(n);
  switch (rol) {
    case "paza":
      return { n: cifra, rest: "la pază" };
    case "poarta":
      return { n: cifra, rest: "la porți" };
    case "medical":
      return { n: cifra, rest: plural(n, "medical", "medicali").slice(cifra.length + 1) };
    case "alt":
      return { n: cifra, rest: "cu alt rol" };
  }
}

/**
 * Rezerva pe roluri, cum se scrie: `null` fără nicio rezervă de la server (rândul nu apare), `[]` când niciun rol nu
 * are pe cineva liber, altfel bucățile rolurilor cu liberi, în ordinea pază, porți, medical, alt rol.
 */
export function partiRezerva(rezerva: Rezerva[]): { n: string; rest: string }[] | null {
  if (rezerva.length === 0) return null;
  const pe = new Map<RolAngajat, number>();
  for (const r of rezerva) pe.set(r.rol, (pe.get(r.rol) ?? 0) + r.liberi);
  return ORDINE_ROLURI.filter((r) => (pe.get(r) ?? 0) > 0).map((r) => liberiDeRol(r, pe.get(r)!));
}

export const TEXT_NIMENI_LIBER = "Niciun angajat liber acum.";
export const INCEPUT_REZERVA = "Liberi acum:";

/** Rândul rezervei ca text: „Liberi acum: 4 la pază · 2 la porți · 1 medical”; „Niciun angajat liber acum.”; sau "". */
export function textRezerva(rezerva: Rezerva[]): string {
  const parti = partiRezerva(rezerva);
  if (parti === null) return "";
  if (parti.length === 0) return TEXT_NIMENI_LIBER;
  return `${INCEPUT_REZERVA} ${parti.map((p) => `${p.n} ${p.rest}`).join(" · ")}`;
}

/**
 * Tabloul nu mai vine. Cu vârsta lui: „… nu a mai sosit de 3 min.”; fără vârstă, cu ora lui pe ceasul serii: „… nu a mai
 * sosit de la 21:47.”; cu un tablou a cărui oră nu se poate citi: „… e vechi.”; fără niciun tablou: „… nu a sosit încă.”
 */
export function textFaraTablou(minute: number | null, aSosit: boolean, laMs: number | null): string {
  if (minute !== null) return `Fără date: tabloul operațional nu a mai sosit de ${minute} min.`;
  if (!aSosit) return "Fără date: tabloul operațional nu a sosit încă.";
  const ora = laMs === null ? "" : oraLocala(laMs);
  return /^\d\d:\d\d$/.test(ora) ? `Fără date: tabloul operațional nu a mai sosit de la ${ora}.` : "Fără date: tabloul operațional e vechi.";
}

/** Personalul unei zone din tabloul serverului, adunat din posturile ei. */
export type PostZona = { prezenti: number; necesar: number; peDrum: number; lipsa: number };

/**
 * Ce arată panoul despre personal, după starea părții `posturi`:
 * - `se_citeste`: serverul nu a răspuns încă; nimic nu se arată ca zero.
 * - `server`: cifrele serverului; `peZona` are personalul zonelor care au un post pe server.
 * - `fara_date`: tabloul nu mai vine sau serverul nu răspunde; `text` spune care.
 * - `panou`: serverul nu are endpoint-ul (404); panoul calculează singur, ca înainte, și spune asta.
 * - `local`: panoul rulează fără server (nu vine de aici, ci din aplicație).
 */
export type VederePersonal =
  | { fel: "se_citeste" }
  /** `rezerva`: rândul rezervei, scris (`textRezerva`), pentru angajatul fără zonă fixă. */
  | { fel: "server"; date: PosturiServer; peZona: Record<string, PostZona>; rezerva: string }
  | { fel: "fara_date"; text: string }
  | { fel: "panou" }
  | { fel: "local" };

/** Personalul care vine de pe server, încă se citește sau nu mai vine: ce arată tabelul zonelor și echipa angajatului. */
export type DinServer = Extract<VederePersonal, { fel: "server" | "fara_date" | "se_citeste" }>;

export function vederePersonal(parte: Parte<PosturiServer> | null): VederePersonal {
  if (parte === null) return { fel: "se_citeste" };
  if (!parte.ok) return parte.neimplementat ? { fel: "panou" } : { fel: "fara_date", text: TEXT_SERVER_TACE };
  const d = parte.date;
  if (d.stare.fel === "fara_date") return { fel: "fara_date", text: textFaraTablou(d.stare.minute, d.stare.aSosit, d.laMs) };
  const peZona: Record<string, PostZona> = {};
  for (const p of d.posturi) {
    if (p.loc.fel !== "zona") continue;
    const z = (peZona[p.loc.id] ??= { prezenti: 0, necesar: 0, peDrum: 0, lipsa: 0 });
    z.prezenti += p.prezenti;
    z.necesar += p.necesar;
    z.peDrum += p.peDrum;
    z.lipsa += p.lipsa;
  }
  return { fel: "server", date: d, peZona, rezerva: textRezerva(d.rezerva) };
}
