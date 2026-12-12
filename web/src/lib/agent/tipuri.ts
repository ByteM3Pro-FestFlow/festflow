// Modelul de vedere al secțiunii „Agent”: ce arată pagina din care un om supraveghează agentul de operațiuni.
// Contractul backendului nu există încă; un task ulterior transformă răspunsul API-ului în aceste tipuri.
// Orele sunt ore ale serii, ca „21:40”.

/** O cifră despre vizitatori: ascunsă sub 10 telefoane, lipsă când serverul nu o dă. */
export type Cifra = { fel: "valoare"; n: number } | { fel: "ascuns" } | { fel: "lipsa" };
export type ModAgent = "oprit" | "supravegheat" | "autonom";
export type StareAgent =
  | { fel: "activ" }
  | { fel: "oprit" }
  | { fel: "pauza"; motiv: "api" | "om" | "necunoscut"; text: string; din: string /* ora serii, "21:40" */ };
export type StareActiune =
  | "propusa" | "in_executie" | "in_anulare" | "aplicata" | "refuzata" | "respinsa" | "anulata" | "expirata" | "esuata";
/** `automata`: agentul o aplică singur; `cu_accept`: așteaptă acceptul omului. */
export type Treapta = "automata" | "cu_accept";
export type Autor = "regula" | "agent" | "om";
export type Loc = { fel: "poarta" | "zona" | "stand" | "alee" | "incident"; id: string; nume: string };
/** O cifră pe care s-a sprijinit decizia, cu ora și sursa ei. */
export type Dovada = {
  eticheta: string; cifra: Cifra; unitate?: string; laOra: string; sursa: string;
  /**
   * `true`: cifra numără vizitatori, deci regula celor 10 se aplică și în browser, oricare ar fi unitatea.
   * `false`: o cifră operațională (angajați, linii, secunde, un raport, un număr de incidente), care nu se ascunde niciodată.
   */
  vizitatori: boolean;
};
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
  /** Ora serii la care a fost aplicată; doar la "aplicata", "in_anulare" și "anulata". */
  aplicataLa?: string;
  /** De ce a fost refuzată ultima anulare cerută de om; doar la "aplicata". */
  anulareRefuzata?: string;
  /** Vine de la server: anularea mai este posibilă. */
  sePoateAnula: boolean;
};
/** Un rând din rezultatul măsurat după o decizie: `maiBine` spune în ce sens e o îmbunătățire, dacă serverul o știe. */
export type RandRezultat = {
  eticheta: string; inainte: Cifra; dupa: Cifra; unitate?: string; maiBine?: "scade" | "creste";
  /** Ca la `Dovada`: `true` pentru o cifră despre vizitatori, ascunsă sub 10; `false` pentru una operațională. */
  vizitatori: boolean;
};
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
  /** "actiune": are acțiuni. "fara_actiune": agentul a hotărât să nu facă nimic, cu motiv. "intrebare": îl întreabă pe om. */
  fel: "actiune" | "fara_actiune" | "intrebare";
  /** Întrebarea pentru om; doar la "intrebare". Răspunsul se dă în chat. */
  intrebare?: string;
};
/** Personalul unei porți față de sosirile din următoarele 15 minute. */
export type PoartaPersonal = {
  id: string; nume: string;
  sosescIn15: Cifra;
  necesari: number | null; prezenti: number | null;
  /** De unde vine estimarea sosirilor. */
  sursa: "zone_apropiere" | "impartire";
  laOra: string; vechimeSec: number; invechit: boolean;
};
export type Scor = {
  acoperire: number;            // 0..1
  minuteNeacoperite: number;    // minute-om
  asteptareMaxSec: number;
  incidenteRezolvate: number; incidentePierdute: number;
  raspunsMediuSec: number | null;
};
/** Scorul simulatorului pentru rularea de acum și pentru cele două rulări de referință. */
export type TreiScoruri = {
  laOra: string;
  acum: Scor | null;
  faraDispecer: Scor | null;
  doarDispecer: Scor | null;
  /** Valorile de referință sunt de la aceeași oră a serii ca rularea de acum, nu de la final. */
  aceeasiOra: boolean;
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
