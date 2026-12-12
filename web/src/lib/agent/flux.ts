// Ce arată fluxul deciziilor și inspectorul: eticheta stării, butoanele, dovezile de pe card, rezultatul după 10 minute
// și comenzile aflate în zbor. Totul e pur, ca să se poată testa fără browser; componentele doar îl afișează.
import { stareaDeciziei, textCifra, textSecunde } from "./text.ts";
import type { Actiune, Cifra, Decizie, Raspuns, Rezultat, StareActiune } from "./tipuri";

/**
 * Starea unei decizii este a acțiunii ei care vine întâi în ordinea: propusa, in_executie, in_anulare, aplicata,
 * anulata, refuzata, esuata, respinsa, expirata. Fără acțiuni (o decizie de a nu face nimic, o întrebare), `null`.
 */
export const stareDecizie = (d: Decizie): StareActiune | null => stareaDeciziei(d);

/** `accent`: doar „Așteaptă acceptul”. `eroare`: refuzată sau eșuată. Restul, `discret`. */
export type Ton = "accent" | "eroare" | "discret";
/**
 * `text` este eticheta; `detaliu`, când există, se adaugă după un punct median, mai discret: „expiră în 4 min”.
 * `nota` este un rând discret sub etichetă: „Anularea a fost refuzată: …”.
 */
export type Eticheta = { text: string; ton: Ton; detaliu?: string; nota?: string };

export const textEticheta = (e: Eticheta) => (e.detaliu ? `${e.text} · ${e.detaliu}` : e.text);

/** Eticheta unei stări, din acțiunile aflate în ea (cel puțin una). */
function etichetaStare(stare: StareActiune, actiuni: Actiune[]): Eticheta {
  switch (stare) {
    case "propusa": {
      // Un termen care nu e un număr finit se tratează ca lipsă.
      const termene = actiuni.flatMap((a) => (a.expiraInMin !== undefined && Number.isFinite(a.expiraInMin) ? [a.expiraInMin] : []));
      if (termene.length === 0) return { text: "Așteaptă acceptul", ton: "accent" };
      const n = Math.max(0, Math.ceil(Math.min(...termene))) || 0;
      return { text: "Așteaptă acceptul", ton: "accent", detaliu: n === 0 ? "expiră acum" : `expiră în ${n} min` };
    }
    case "in_executie":
      return { text: "Se aplică", ton: "discret" };
    case "in_anulare":
      return { text: "Se anulează", ton: "discret" };
    case "aplicata": {
      const la = actiuni.find((a) => a.aplicataLa)?.aplicataLa;
      const refuz = actiuni.find((a) => a.anulareRefuzata)?.anulareRefuzata;
      return {
        text: la ? `Aplicată la ${la}` : "Aplicată",
        ton: "discret",
        ...(refuz ? { nota: `Anularea a fost refuzată: ${refuz}` } : {}),
      };
    }
    case "anulata":
      return { text: "Anulată", ton: "discret" };
    case "refuzata": {
      const motiv = actiuni.find((a) => a.motivRefuz)?.motivRefuz;
      return { text: motiv ? `Refuzată: ${motiv}` : "Refuzată", ton: "eroare" };
    }
    case "esuata":
      return { text: "Eșuată: simulatorul nu a răspuns", ton: "eroare" };
    case "respinsa":
      return { text: "Respinsă", ton: "discret" };
    case "expirata":
      return { text: "Expirată: nu a fost acceptată la timp", ton: "discret" };
    case "necunoscuta":
      return { text: "Stare necunoscută", ton: "discret" };
  }
}

export const etichetaActiune = (a: Actiune): Eticheta => etichetaStare(a.stare, [a]);

/** Eticheta de pe cardul unei decizii: starea care are întâietate sau felul deciziei, când nu are acțiuni. */
export function eticheta(d: Decizie): Eticheta {
  if (d.fel === "fara_actiune") return { text: "Nicio acțiune", ton: "discret" };
  if (d.fel === "intrebare") return { text: "Agentul întreabă", ton: "discret" };
  const stare = stareDecizie(d);
  if (!stare) return { text: "Nicio acțiune", ton: "discret" };
  return etichetaStare(
    stare,
    d.actiuni.filter((a) => a.stare === stare),
  );
}

export type Butoane = { accepta: boolean; respinge: boolean; anuleaza: boolean };

/** Ce poate face omul cu o decizie: acceptă sau respinge o propunere, anulează ce s-a aplicat, dacă serverul mai permite. */
export function butoane(d: Decizie): Butoane {
  const stare = d.fel === "actiune" ? stareDecizie(d) : null;
  return {
    accepta: stare === "propusa",
    respinge: stare === "propusa",
    anuleaza: stare === "aplicata" && d.actiuni.some((a) => a.stare === "aplicata" && a.sePoateAnula),
  };
}

/** Numele locului din prima acțiune care are unul. */
export const locDecizie = (d: Decizie): string | null => d.actiuni.find((a) => a.loc)?.loc?.nume ?? null;

export type Filtru = "toate" | "asteapta";

const asteapta = (d: Decizie) => d.fel === "actiune" && stareDecizie(d) === "propusa";

export const filtreaza = (decizii: Decizie[], filtru: Filtru): Decizie[] => (filtru === "toate" ? decizii : decizii.filter(asteapta));

export const numarAsteapta = (decizii: Decizie[]): number => decizii.filter(asteapta).length;

// Numere în română: „1 angajat”, „2 angajați”, „20 de angajați”. „de” vine de la 20 în sus, când ultimele două cifre
// sunt 00 sau între 20 și 99 (101 angajați, 120 de angajați).
const cuDe = (n: number) => {
  const rest = Math.abs(n) % 100;
  return Math.abs(n) >= 20 && (rest === 0 || rest >= 20);
};

function plural(n: number, unu: string, multi: string): string {
  const numar = n.toLocaleString("ro-RO");
  if (n === 1) return `${numar} ${unu}`;
  return cuDe(n) ? `${numar} de ${multi}` : `${numar} ${multi}`;
}

export const textAngajati = (n: number) => plural(n, "angajat", "angajați");
export const textOameni = (n: number) => plural(n, "om", "oameni");

/** Unitatea cifrelor despre angajați; ele se colorează cu violetul angajaților. */
export const esteAngajati = (unitate?: string) => unitate === "angajați";

/**
 * Cifra pe care o vede omul: o cifră despre vizitatori sub 10 devine ascunsă (chiar dacă serverul o trimite, ca să nu
 * apară niciodată un grup mai mic de 10 persoane), un număr care nu e finit sau e negativ devine lipsă, iar −0 devine 0.
 * Cifrele dovezilor și ale rezultatului sunt numărători, durate sau oameni: una negativă e o eroare a datelor, deci
 * se arată ca liniuță și nu intră în niciun verdict.
 * Regula celor 10 ține de `vizitatori`, nu de unitate: „5 persoane” e la fel de ascuns ca „5”.
 */
export function vizibila(c: Cifra, vizitatori: boolean): Cifra {
  if (c.fel !== "valoare") return c;
  if (!Number.isFinite(c.n) || c.n < 0) return { fel: "lipsa" };
  if (vizitatori && c.n > 0 && c.n < 10) return { fel: "ascuns" };
  return c.n === 0 ? { fel: "valoare", n: 0 } : c;
}

/**
 * O cifră cu unitatea ei, cum se arată omului, după `vizibila`. Unitățile: „angajați” și „oameni” cu plural, „s” ca
 * durată, „%” lipit de număr, „raport” (o parte din 1) ca procent; orice altă unitate se scrie după număr.
 */
export function textValoare(c: Cifra, unitate: string | undefined, vizitatori: boolean): string {
  const v = vizibila(c, vizitatori);
  if (v.fel !== "valoare") return textCifra(v);
  const n = v.n;
  switch (unitate) {
    case "angajați":
      return textAngajati(n);
    case "oameni":
      return textOameni(n);
    case "s":
      return textSecunde(n);
    case "%":
      return `${n.toLocaleString("ro-RO")}%`;
    case "raport":
      return `${Math.round(n * 100) || 0}%`;
    default:
      return textCifra(v, unitate);
  }
}

export type Chip = { eticheta: string; valoare: string; laOra: string; angajati: boolean };

/** Dovezile de pe card: primele trei, în ordinea primită (cele mai importante întâi). Inspectorul le arată pe toate. */
export const chipuri = (d: Decizie, cate = 3): Chip[] =>
  d.dovezi.slice(0, cate).map((x) => ({
    eticheta: x.eticheta,
    valoare: textValoare(x.cifra, x.unitate, x.vizitatori),
    laOra: x.laOra,
    angajati: esteAngajati(x.unitate),
  }));

export type RandText = {
  eticheta: string;
  inainte: string;
  dupa: string;
  /** Doar când serverul spune ce sens e mai bun și ambele cifre văzute de om sunt numere, diferite. */
  sens: "mai bine" | "mai rău" | null;
  angajati: boolean;
  text: string;
};

export const titluRezultat = (r: Rezultat) => `După 10 minute (${r.masuratLa})`;

/**
 * Rândurile rezultatului. Sensul se judecă doar din ce vede omul: dacă o parte e ascunsă (sub 10 sau „prea puțini”)
 * sau lipsește, rândul nu primește niciun verdict, altfel „prea puțini → 12, mai bine” ar spune ce ascundem.
 */
export function randuriRezultat(r: Rezultat): RandText[] {
  return r.randuri.map((x) => {
    const inainteV = vizibila(x.inainte, x.vizitatori);
    const dupaV = vizibila(x.dupa, x.vizitatori);
    let sens: RandText["sens"] = null;
    if (x.maiBine && inainteV.fel === "valoare" && dupaV.fel === "valoare" && inainteV.n !== dupaV.n) {
      const scade = dupaV.n < inainteV.n;
      sens = scade === (x.maiBine === "scade") ? "mai bine" : "mai rău";
    }
    const inainte = textValoare(x.inainte, x.unitate, x.vizitatori);
    const dupa = textValoare(x.dupa, x.unitate, x.vizitatori);
    return {
      eticheta: x.eticheta,
      inainte,
      dupa,
      sens,
      angajati: esteAngajati(x.unitate),
      text: `${x.eticheta} ${inainte} → ${dupa}${sens ? `, ${sens}` : ""}`,
    };
  });
}

/** Unde merge focusul când elementul lui dispare: primul candidat care mai există. Niciodată pe `<body>`. */
export const tintaFocus = (candidati: string[], exista: (id: string) => boolean): string | null =>
  candidati.find(exista) ?? null;

// Comenzile în zbor: cât o comandă pentru o decizie așteaptă răspunsul, nicio altă comandă pentru aceeași decizie nu
// pleacă, nici de pe card, nici din inspector. Un răspuns `ok: false` lasă mesajul lângă butoane până la comanda următoare.
export type Comanda = "accepta" | "respinge" | "anuleaza";

export const TEXT_COMANDA: Record<Comanda, { gata: string; inZbor: string }> = {
  accepta: { gata: "Acceptă", inZbor: "Se acceptă…" },
  respinge: { gata: "Respinge", inZbor: "Se respinge…" },
  anuleaza: { gata: "Anulează", inZbor: "Se anulează…" },
};

export type RegistruZbor = { inZbor: Record<string, Comanda>; erori: Record<string, string> };

export const ZBOR_GOL: RegistruZbor = { inZbor: {}, erori: {} };

const fara = <V>(o: Record<string, V>, cheie: string): Record<string, V> => {
  const copie = { ...o };
  delete copie[cheie];
  return copie;
};

/** Pornește o comandă; dacă decizia are deja una în zbor, întoarce același registru (nu pleacă nimic). */
export function porneste(r: RegistruZbor, decizieId: string, comanda: Comanda): RegistruZbor {
  if (decizieId in r.inZbor) return r;
  return { inZbor: { ...r.inZbor, [decizieId]: comanda }, erori: fara(r.erori, decizieId) };
}

/** Încheie comanda unei decizii; la eșec păstrează mesajul. Fără o comandă în zbor, întoarce același registru. */
export function termina(r: RegistruZbor, decizieId: string, raspuns: Raspuns): RegistruZbor {
  if (!(decizieId in r.inZbor)) return r;
  return {
    inZbor: fara(r.inZbor, decizieId),
    erori: raspuns.ok ? fara(r.erori, decizieId) : { ...r.erori, [decizieId]: raspuns.mesaj },
  };
}

export const MESAJ_FARA_RASPUNS = "Comanda nu a ajuns la server. Încearcă din nou.";

/** Registrul comun pentru o pagină: `ruleaza` întoarce `null` când comanda nu a plecat, fiindcă alta era în zbor. */
export function creeazaZbor() {
  let stare = ZBOR_GOL;
  const ascultatori = new Set<() => void>();
  const schimba = (nou: RegistruZbor) => {
    if (nou === stare) return;
    stare = nou;
    for (const f of ascultatori) f();
  };
  return {
    stare: () => stare,
    abonare(f: () => void) {
      ascultatori.add(f);
      return () => {
        ascultatori.delete(f);
      };
    },
    async ruleaza(decizieId: string, comanda: Comanda, trimite: () => Promise<Raspuns>): Promise<Raspuns | null> {
      const pornit = porneste(stare, decizieId, comanda);
      if (pornit === stare) return null;
      schimba(pornit);
      let raspuns: Raspuns;
      try {
        raspuns = await trimite();
      } catch {
        raspuns = { ok: false, mesaj: MESAJ_FARA_RASPUNS };
      }
      schimba(termina(stare, decizieId, raspuns));
      return raspuns;
    },
  };
}

export type Zbor = ReturnType<typeof creeazaZbor>;
