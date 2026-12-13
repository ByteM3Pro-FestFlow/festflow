// Modelul de vedere al secțiunii „Agent”: ce arată pagina din care un om supraveghează agentul de operațiuni.
// Răspunsurile API-ului devin aceste tipuri doar în `din-api.ts`; restul paginii nu știe numele câmpurilor din contract.
// Orele sunt ore ale serii, ca „21:40”.

/** O cifră despre vizitatori: ascunsă sub 10 telefoane, lipsă când serverul nu o dă. */
export type Cifra = { fel: "valoare"; n: number } | { fel: "ascuns" } | { fel: "lipsa" };
export type ModAgent = "oprit" | "supravegheat" | "autonom";
export type StareAgent =
  | { fel: "activ" }
  | { fel: "oprit" }
  /** `din`: ora serii la care a intrat în pauză, doar când serverul o spune (contractul de acum nu o dă). */
  | { fel: "pauza"; motiv: "api" | "om" | "necunoscut"; text: string; din?: string /* ora serii, "21:40" */ }
  /** Agentul nu este configurat pe server: modul nu se poate schimba. */
  | { fel: "indisponibil"; text: string }
  /** Pagina nu a primit încă prima stare de la server. */
  | { fel: "necitit" };
export type StareActiune =
  | "propusa" | "in_executie" | "in_anulare" | "aplicata" | "refuzata" | "respinsa" | "anulata" | "expirata" | "esuata"
  /** O stare pe care serverul o trimite, dar pe care panoul nu o cunoaște încă. */
  | "necunoscuta";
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
  /** Momentul expirării pe ceasul serii, în ms; doar la "propusa". Eticheta îl pune lângă ceasul serii din tablou. */
  expiraLaMs?: number;
  /** Textul limitei care a oprit-o; doar la "refuzata". */
  motivRefuz?: string;
  /** Ora serii la care a fost aplicată; doar la "aplicata", "in_anulare" și "anulata". */
  aplicataLa?: string;
  /** De ce a fost refuzată ultima anulare cerută de om; doar la "aplicata". */
  anulareRefuzata?: string;
  /** Vine de la server: anularea mai este posibilă. */
  sePoateAnula: boolean;
  /** Câți angajați, de unde și unde; doar la mutările de angajați. */
  mutare?: { n: number; deLa: Loc | null; la: Loc };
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
  /** Numărul schimbării de pe server: o versiune cu număr mai mic decât cea știută este mai veche și nu o înlocuiește. */
  revizie?: number;
  /** Momentul deciziei pe ceasul serii, în ms, ca o decizie sosită mai târziu să-și găsească locul în flux. */
  moment?: number;
  /** O comandă a primit 404: serverul nu mai are decizia. Cardul rămâne, fără butoane, și spune asta. */
  negasita?: true;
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
  /** Vârsta tabloului operațional, în secunde, cum o spune serverul; `null` când nu o spune. */
  laOra: string; vechimeSec: number | null; invechit: boolean;
};
/**
 * `null`: simulatorul nu trimite cifra (de exemplu, timpul de răspuns înainte de primul incident) sau a trimis una
 * negativă, pe care contractul nu o permite.
 */
export type Scor = {
  acoperireMedie: number | null;          // 0..1, media de la începutul serii
  minuteNeacoperite: number | null;       // minute-om
  asteptareMaxSec: number | null;
  minuteCoadaPorti: number | null; // minute-om petrecute la cozile porților
  incidenteRezolvate: number | null; incidentePierdute: number | null;
  raspunsMediuSec: number | null;
  serviti: number | null; renuntari: number | null;   // la standuri
  intrati: number | null;
  mutari: number | null;                  // mutări de angajați
};
/** Scorul simulatorului pentru rularea de acum și pentru cele două rulări de referință ale aceleiași seri. */
export type TreiScoruri = {
  laOra: string;
  acum: Scor | null;
  /** Rulările de referință, tăiate la aceeași oră a serii ca rularea de acum; null când nu sunt comparabile. */
  referinte: { faraDispecer: Scor; doarDispecer: Scor } | null;
  /** Adevărat când tabloul operațional nu mai vine: cifrele sunt ultimele primite, nu cele de acum. */
  vechi?: boolean;
};
/** Rolul unui angajat din tabloul operațional; `alt` pentru un rol pe care panoul nu îl cunoaște încă. */
export type RolAngajat = "poarta" | "paza" | "medical" | "alt";
/**
 * Un loc din tabloul operațional și oamenii lui (`PostStaffing`). Toate cifrele vin calculate de server; `lipsa` este
 * `necesar − prezenți − pe drum`, niciodată sub zero. `loc.fel` este `necunoscut` pentru un fel de loc nou, păstrat
 * doar când serverul îi dă un nume.
 */
export type Post = {
  loc: { fel: Loc["fel"] | "necunoscut"; id: string; nume: string };
  /** De ce e nevoie de oameni aici, cum o scrie serverul. */
  eticheta?: string;
  necesar: number;
  prezenti: number;
  peDrum: number;
  /** Câți dintre cei de la post sau de pe drum au fost trimiși printr-o comandă. */
  fixati: number;
  lipsa: number;
  /** 0..1, după regulile dispecerului. */
  gravitate: number;
  /** De când e nevoie de oameni aici, pe ceasul serii, în ms. */
  deLaMs?: number;
  /** Cifrele din spatele nevoii, ca text, cum le scrie serverul (doar ce măsoară centrul de operațiuni). */
  detaliu?: string;
  /** Oamenii locului pe roluri: `cati` = prezenți + pe drum. */
  peRoluri: { rol: RolAngajat; cati: number }[];
};
/** Angajații unui rol aflați în tură; `liberi` și `fixati` sunt părți din `total`. */
export type Rezerva = { rol: RolAngajat; total: number; liberi: number; fixati: number };
/**
 * Personalul din tabloul operațional al serverului (`GET .../operations`). `fara_date`: tabloul nu mai vine; cifrele
 * sunt atunci ultimele știute și nu se arată. `minute`: de cât timp, când serverul spune (`age_seconds`); `aSosit`:
 * serverul a primit cândva un tablou (are `as_of`), chiar dacă nu spune de când. `necitite`: rândurile care nu au
 * forma contractului și au fost lăsate deoparte.
 */
export type PosturiServer = {
  stare: { fel: "ok" } | { fel: "fara_date"; minute: number | null; aSosit: boolean };
  /** Momentul tabloului pe ceasul serii, în ms; `null` înainte de primul tablou. */
  laMs: number | null;
  simulat: boolean;
  posturi: Post[];
  rezerva: Rezerva[];
  necitite: number;
};
/**
 * O regulă permanentă dată agentului de om. `sursa`: de unde vine (propusă în chat și confirmată, sau scrisă în panou);
 * `null` când serverul spune altceva. Ora adăugării nu se arată: e pe ceasul real, nu pe al serii.
 */
export type Regula = { id: string; text: string; sursa: "chat" | "panou" | null };
/** Părțile paginii care se citesc separat de pe server; fiecare poate lipsi fără să le strice pe celelalte. */
export type ParteTablou = "decizii" | "porti" | "scor" | "reguli";
export type TablouAgent = {
  mod: ModAgent; stare: StareAgent;
  decizii: Decizie[];           // cele mai noi întâi
  porti: PoartaPersonal[];
  scor: TreiScoruri | null;
  reguli: Regula[];
  /** Personalul din tabloul operațional: datele sau de ce lipsesc; `null` cât nu a fost citit. */
  posturi: Parte<PosturiServer> | null;
  oraSerii: string;
  /** Ceasul serii pus la zi în pagină (o dată pe secundă), pentru termenele propunerilor; `null` cât nu se știe. */
  ceas: CeasSerii | null;
  simulat: boolean;
  /** Părțile pe care serverul nu le-a dat la ultima citire, cu motivul: pagina scrie „fără date”, nu zero. */
  faraDate: Partial<Record<ParteTablou, string>>;
  /** Pagina ține doar cele mai noi 200 de decizii; `true` când au fost mai multe și cele vechi au plecat. */
  deciziiTaiate: boolean;
  /** Id-urile deciziilor trimise de server care nu au forma contractului (sau `?N` fără id): se numără, nu se arată. */
  necitite: string[];
  /** Modul cerut de om, cât serverul nu a răspuns; ține și când omul pleacă din secțiune și revine. */
  modInZbor: ModAgent | null;
  /** Regulile a căror ștergere așteaptă răspunsul serverului. */
  reguliInZbor: string[];
  /** Dacă scrierile cer PIN; `null` până la prima citire. */
  cerePin: boolean | null;
};
/** O citire a ceasului serii: ora de acum și cât de repede merge, ca pagina să știe ora și între două citiri. */
export type CeasSerii = { acumMs: number; viteza: number; merge: boolean };
/**
 * O parte a tabloului citită de server: datele, sau de ce lipsesc, în cuvinte. `neimplementat`: serverul a răspuns 404,
 * adică nu are încă endpoint-ul; pagina o reîncearcă mai rar.
 */
export type Parte<T> = { ok: true; date: T } | { ok: false; text: string; neimplementat?: true };
/**
 * Ce întoarce ruta `GET /api/server/agent`: părțile cerute, fiecare reușită sau nu pe cont propriu. O parte care
 * lipsește din obiect nu a fost cerută. `revizie` este numărul de la care se cer schimbările deciziilor.
 */
export type InstantaneuAgent = {
  ceas: CeasSerii | null;
  simulat: boolean | null;
  agent?: Parte<{ mod: ModAgent; stare: StareAgent }>;
  decizii?: Parte<{ decizii: Decizie[]; revizie: number; necitite: string[] }>;
  porti?: Parte<PoartaPersonal[]>;
  scor?: Parte<TreiScoruri | null>;
  reguli?: Parte<Regula[]>;
  posturi?: Parte<PosturiServer>;
  /** Dacă scrierile spre agent cer PIN-ul operatorului (`CONTROL_PIN` configurat pe serverul panoului). */
  cerePin?: boolean;
};
/** `anulat`: omul a renunțat la comandă (în fereastra PIN-ului); nimic nu a plecat și nu e nimic de spus. */
/** `revizie`: la o comandă eșuată pe o decizie, revizia deciziei de atunci (mesajul nu mai ține după una mai nouă). */
export type Raspuns = { ok: true } | { ok: false; mesaj: string; anulat?: true; revizie?: number };
export type ComenziAgent = {
  accepta(decizieId: string): Promise<Raspuns>;
  respinge(decizieId: string): Promise<Raspuns>;
  anuleaza(decizieId: string): Promise<Raspuns>;
  schimbaModul(mod: ModAgent): Promise<Raspuns>;
  stergeRegula(id: string): Promise<Raspuns>;
};
