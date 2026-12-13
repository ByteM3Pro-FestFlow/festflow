import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { test } from "node:test";
import type * as T from "./tipuri.ts";

/**
 * Modelul de vedere este contractul dintre pagina Agent și cele patru taskuri care o umplu în paralel.
 * Copia de mai jos este forma cerută; verificarea de tipuri (`tsc`, `next build`) pică dacă `tipuri.ts` se abate.
 */
type Egal<A, B> = (<X>() => X extends A ? 1 : 2) extends <X>() => X extends B ? 1 : 2 ? true : false;
const egal = <E extends true>(): E => true as E;

type SCifra = { fel: "valoare"; n: number } | { fel: "ascuns" } | { fel: "lipsa" };
type SModAgent = "oprit" | "supravegheat" | "autonom";
type SStareAgent =
  | { fel: "indisponibil"; text: string }
  | { fel: "activ" }
  | { fel: "oprit" }
  | { fel: "pauza"; motiv: "api" | "om" | "necunoscut"; text: string; din?: string }
  | { fel: "necitit" };
type SStareActiune =
  | "propusa" | "in_executie" | "in_anulare" | "aplicata" | "refuzata" | "respinsa" | "anulata" | "expirata" | "esuata" | "necunoscuta";
type STreapta = "automata" | "cu_accept";
type SAutor = "regula" | "agent" | "om";
type SLoc = { fel: "poarta" | "zona" | "stand" | "alee" | "incident"; id: string; nume: string };
type SDovada = { eticheta: string; cifra: SCifra; unitate?: string; laOra: string; sursa: string; vizitatori: boolean };
type SActiune = {
  id: string;
  fel: string;
  text: string;
  treapta: STreapta;
  stare: SStareActiune;
  loc: SLoc | null;
  expiraLaMs?: number;
  motivRefuz?: string;
  aplicataLa?: string;
  anulareRefuzata?: string;
  sePoateAnula: boolean;
  mutare?: { n: number; deLa: SLoc | null; la: SLoc };
};
type SRandRezultat = { eticheta: string; inainte: SCifra; dupa: SCifra; unitate?: string; maiBine?: "scade" | "creste"; vizitatori: boolean };
type SRezultat = { masuratLa: string; randuri: SRandRezultat[] };
type SDecizie = {
  id: string;
  laOra: string;
  declansator: string;
  rezumat: string;
  motiv: string;
  dovezi: SDovada[];
  actiuni: SActiune[];
  rezultat: SRezultat | null;
  simulat: boolean;
  fel: "actiune" | "fara_actiune" | "intrebare";
  intrebare?: string;
  revizie?: number;
  moment?: number;
  negasita?: true;
};
type SPoartaPersonal = {
  id: string;
  nume: string;
  deschisa: boolean | null;
  sosescIn15: SCifra;
  coada: number | null;
  asteptareSec: number | null;
  necesari: number | null;
  prezenti: number | null;
  peDrum: number | null;
  lipsa: number | null;
  sursa: "zone_apropiere" | "impartire" | "intrari";
  laOra: string;
  vechimeSec: number | null;
  invechit: boolean;
};
type SScor = {
  acoperireMedie: number | null;
  minuteNeacoperite: number | null;
  asteptareMaxSec: number | null;
  minuteCoadaPorti: number | null;
  incidenteRezolvate: number | null;
  incidentePierdute: number | null;
  raspunsMediuSec: number | null;
  serviti: number | null;
  renuntari: number | null;
  intrati: number | null;
  mutari: number | null;
};
type STreiScoruri = {
  laOra: string;
  acum: SScor | null;
  referinte: { faraDispecer: SScor; doarDispecer: SScor } | null;
  vechi?: boolean;
};
type SRegula = { id: string; text: string; sursa: "chat" | "panou" | null };
type SRolAngajat = "poarta" | "paza" | "medical" | "alt";
type SPost = {
  loc: { fel: SLoc["fel"] | "necunoscut"; id: string; nume: string };
  eticheta?: string;
  necesar: number;
  prezenti: number;
  peDrum: number;
  fixati: number;
  lipsa: number;
  gravitate: number;
  deLaMs?: number;
  detaliu?: string;
  peRoluri: { rol: SRolAngajat; cati: number }[];
};
type SRezerva = { rol: SRolAngajat; total: number; liberi: number; fixati: number };
type SPosturiServer = {
  stare: { fel: "ok" } | { fel: "fara_date"; minute: number | null; aSosit: boolean };
  laMs: number | null;
  simulat: boolean;
  posturi: SPost[];
  rezerva: SRezerva[];
  necitite: number;
};
type STablouAgent = {
  mod: SModAgent;
  stare: SStareAgent;
  decizii: SDecizie[];
  porti: SPoartaPersonal[];
  scor: STreiScoruri | null;
  reguli: SRegula[];
  posturi: SParte<SPosturiServer> | null;
  oraSerii: string;
  ceas: SCeasSerii | null;
  simulat: boolean;
  faraDate: Partial<Record<SParteTablou, string>>;
  deciziiTaiate: boolean;
  necitite: string[];
  modInZbor: SModAgent | null;
  reguliInZbor: string[];
  cerePin: boolean | null;
};
type SParteTablou = "decizii" | "porti" | "scor" | "reguli";
type SCeasSerii = { acumMs: number; viteza: number; merge: boolean };
type SParte<D> = { ok: true; date: D } | { ok: false; text: string; neimplementat?: true };
type SInstantaneuAgent = {
  ceas: SCeasSerii | null;
  simulat: boolean | null;
  agent?: SParte<{ mod: SModAgent; stare: SStareAgent }>;
  decizii?: SParte<{ decizii: SDecizie[]; revizie: number; necitite: string[] }>;
  porti?: SParte<SPoartaPersonal[]>;
  scor?: SParte<STreiScoruri | null>;
  reguli?: SParte<SRegula[]>;
  posturi?: SParte<SPosturiServer>;
  cerePin?: boolean;
};
type SRaspuns = { ok: true } | { ok: false; mesaj: string; anulat?: true; revizie?: number };
type SComenziAgent = {
  accepta(decizieId: string): Promise<SRaspuns>;
  respinge(decizieId: string): Promise<SRaspuns>;
  anuleaza(decizieId: string): Promise<SRaspuns>;
  schimbaModul(mod: SModAgent): Promise<SRaspuns>;
  stergeRegula(id: string): Promise<SRaspuns>;
};

const verificari = [
  egal<Egal<T.Cifra, SCifra>>(),
  egal<Egal<T.ModAgent, SModAgent>>(),
  egal<Egal<T.StareAgent, SStareAgent>>(),
  egal<Egal<T.StareActiune, SStareActiune>>(),
  egal<Egal<T.Treapta, STreapta>>(),
  egal<Egal<T.Autor, SAutor>>(),
  egal<Egal<T.Loc, SLoc>>(),
  egal<Egal<T.Dovada, SDovada>>(),
  egal<Egal<T.Actiune, SActiune>>(),
  egal<Egal<T.RandRezultat, SRandRezultat>>(),
  egal<Egal<T.Rezultat, SRezultat>>(),
  egal<Egal<T.Decizie, SDecizie>>(),
  egal<Egal<T.PoartaPersonal, SPoartaPersonal>>(),
  egal<Egal<T.Scor, SScor>>(),
  egal<Egal<T.TreiScoruri, STreiScoruri>>(),
  egal<Egal<T.Regula, SRegula>>(),
  egal<Egal<T.RolAngajat, SRolAngajat>>(),
  egal<Egal<T.Post, SPost>>(),
  egal<Egal<T.Rezerva, SRezerva>>(),
  egal<Egal<T.PosturiServer, SPosturiServer>>(),
  egal<Egal<T.TablouAgent, STablouAgent>>(),
  egal<Egal<T.ParteTablou, SParteTablou>>(),
  egal<Egal<T.CeasSerii, SCeasSerii>>(),
  egal<Egal<T.Parte<number>, SParte<number>>>(),
  egal<Egal<T.InstantaneuAgent, SInstantaneuAgent>>(),
  egal<Egal<T.Raspuns, SRaspuns>>(),
  egal<Egal<T.ComenziAgent, SComenziAgent>>(),
];

const NUME = [
  "Cifra",
  "ModAgent",
  "StareAgent",
  "StareActiune",
  "Treapta",
  "Autor",
  "Loc",
  "Dovada",
  "Actiune",
  "RandRezultat",
  "Rezultat",
  "Decizie",
  "PoartaPersonal",
  "Scor",
  "TreiScoruri",
  "Regula",
  "RolAngajat",
  "Post",
  "Rezerva",
  "PosturiServer",
  "TablouAgent",
  "ParteTablou",
  "CeasSerii",
  "Parte",
  "InstantaneuAgent",
  "Raspuns",
  "ComenziAgent",
];

test("tipuri.ts exportă exact tipurile modelului de vedere, cu numele cerute", () => {
  const sursa = readFileSync(join(import.meta.dirname, "tipuri.ts"), "utf8");
  const exportate = [...sursa.matchAll(/^export type (\w+)/gm)].map((m) => m[1]);
  assert.deepEqual([...exportate].sort(), [...NUME].sort());
  // Nimic altceva în afară de tipuri: modelul de vedere nu are cod.
  assert.doesNotMatch(sursa, /^export (?:const|function|class|let|default)/m);
  assert.equal(verificari.length, NUME.length);
});
