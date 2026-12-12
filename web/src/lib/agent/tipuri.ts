// Modelul de vedere al secțiunii „Agent”: ce arată pagina din care un om supraveghează agentul de operațiuni.
// Contractul backendului nu există încă; un task ulterior transformă răspunsul API-ului în aceste tipuri.
// Orele sunt ore ale serii, ca „21:40”.

/** O cifră despre vizitatori: ascunsă sub 10 telefoane, lipsă când serverul nu o dă. */
export type Cifra = { fel: "valoare"; n: number } | { fel: "ascuns" } | { fel: "lipsa" };
export type ModAgent = "oprit" | "supravegheat" | "autonom";
export type StareAgent =
  | { fel: "activ" }
  | { fel: "oprit" }
  | { fel: "pauza"; motiv: "api" | "om" | "necunoscut"; text: string; din: string /* ora serii, "21:40" */ }
  /** Agentul nu este configurat pe server: modul nu se poate schimba. */
  | { fel: "indisponibil"; text: string };
export type StareActiune =
  | "propusa" | "in_executie" | "aplicata" | "refuzata" | "respinsa" | "anulata" | "expirata" | "esuata";
/** `automata`: agentul o aplică singur; `cu_accept`: așteaptă acceptul omului. */
export type Treapta = "automata" | "cu_accept";
export type Autor = "regula" | "agent" | "om";
export type Loc = { fel: "poarta" | "zona" | "stand" | "alee" | "incident"; id: string; nume: string };
/** O cifră pe care s-a sprijinit decizia, cu ora și sursa ei. */
export type Dovada = { eticheta: string; cifra: Cifra; unitate?: string; laOra: string; sursa: string };
export type Actiune = {
  id: string;
  fel: string;            // de ex. "muta_angajati"
  text: string;           // propoziția arătată omului
  treapta: Treapta;
  stare: StareActiune;
  loc: Loc | null;
  /** Minute ale serii până expiră propunerea; doar la "propusa". */
  expiraInMin?: number;
  /** Textul limitei care a oprit-o; doar la "refuzata". */
  motivRefuz?: string;
  /** Ora serii la care a fost aplicată; doar la "aplicata" și "anulata". */
  aplicataLa?: string;
  /** Vine de la server: anularea mai este posibilă. */
  sePoateAnula: boolean;
};
/** Un rând din rezultatul măsurat după o decizie: `maiBine` spune în ce sens e o îmbunătățire. */
export type RandRezultat = { eticheta: string; inainte: Cifra; dupa: Cifra; unitate?: string; maiBine: "scade" | "creste" };
export type Rezultat = { masuratLa: string; randuri: RandRezultat[] };
export type Decizie = {
  id: string;
  laOra: string;          // ora serii, "21:40"
  declansator: string;
  rezumat: string;        // ce a hotărât, o propoziție
  motiv: string;          // de ce, o propoziție
  dovezi: Dovada[];
  actiuni: Actiune[];
  rezultat: Rezultat | null;
  simulat: boolean;
};
/** Personalul unei porți față de sosirile din următoarele 15 minute. Toate cifrele vin calculate de backend. */
export type PoartaPersonal = {
  id: string; nume: string;
  /** `null` când backendul nu are tabloul operațional al porții; atunci lipsesc și angajații, coada și lipsa. */
  deschisa: boolean | null;
  /** Lipsește ({ fel: "lipsa" }) la o poartă din interior, calculată doar din intrări și coadă. */
  sosescIn15: Cifra;
  coada: number | null;            // oameni în coadă acum
  asteptareSec: number | null;     // timpul de așteptare acum
  necesari: number | null; prezenti: number | null;
  peDrum: number | null;           // angajați aflați pe drum spre poartă
  /** Câți lipsesc, calculat de backend: necesari − prezenți − pe drum. Negativ când sunt în plus. */
  lipsa: number | null;
  /** De unde vine estimarea sosirilor. */
  sursa: "zone_apropiere" | "impartire" | "intrari";
  laOra: string; vechimeSec: number; invechit: boolean;
};
export type Scor = {
  acoperireMedie: number;          // 0..1, media de la începutul serii
  minuteNeacoperite: number;       // minute-om
  asteptareMaxSec: number;
  minuteCoadaPorti: number;        // minute-om petrecute la cozile porților
  incidenteRezolvate: number; incidentePierdute: number;
  raspunsMediuSec: number | null;
  serviti: number; renuntari: number;   // la standuri
  intrati: number;
  mutari: number;                  // mutări de angajați
};
/** Scorul simulatorului pentru rularea de acum și pentru cele două rulări de referință ale aceleiași seri. */
export type TreiScoruri = {
  laOra: string;
  acum: Scor | null;
  /** Rulările de referință, tăiate la aceeași oră a serii ca rularea de acum; null când nu sunt comparabile. */
  referinte: { faraDispecer: Scor; doarDispecer: Scor } | null;
};
/** O regulă permanentă dată agentului de om. */
export type Regula = { id: string; text: string; adaugataLa: string };
export type TablouAgent = {
  mod: ModAgent; stare: StareAgent;
  decizii: Decizie[];           // cele mai noi întâi
  porti: PoartaPersonal[];
  scor: TreiScoruri | null;
  reguli: Regula[];
  oraSerii: string;
  simulat: boolean;
};
export type Raspuns = { ok: true } | { ok: false; mesaj: string };
export type ComenziAgent = {
  accepta(decizieId: string): Promise<Raspuns>;
  respinge(decizieId: string): Promise<Raspuns>;
  anuleaza(decizieId: string): Promise<Raspuns>;
  schimbaModul(mod: ModAgent): Promise<Raspuns>;
  stergeRegula(id: string): Promise<Raspuns>;
};
