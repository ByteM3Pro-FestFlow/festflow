// Ce arată fluxul deciziilor și inspectorul: eticheta stării, butoanele, dovezile de pe card, rezultatul după 10 minute
// și comenzile aflate în zbor. Totul e pur, ca să se poată testa fără browser; componentele doar îl afișează.
import { oraLocala } from "../ora.ts";
import { textAngajati, UNITATE_LIPSA } from "./cuvinte.ts";
import { numarCuSemn, plural, procentIntreg, stareaDeciziei, textCifra, textSecunde } from "./text.ts";
import type { Actiune, CeasSerii, Cifra, Decizie, Raspuns, Rezultat, StareActiune } from "./tipuri";

/**
 * Starea unei decizii este a acțiunii ei care vine întâi în ordinea: propusa, in_executie, in_anulare, aplicata,
 * anulata, refuzata, esuata, respinsa, expirata. Fără acțiuni (o decizie de a nu face nimic, o întrebare), `null`.
 */
export const stareDecizie = (d: Decizie): StareActiune | null => stareaDeciziei(d);

/** `accent`: doar „Așteaptă acceptul”. `eroare`: refuzată sau eșuată. Restul, `discret`. */
export type Ton = "accent" | "eroare" | "discret";
/**
 * `text` este eticheta; `detaliu`, când există, se adaugă după un punct median, mai discret: „expiră la 21:40 · în circa 40 s”.
 * `nota` este un rând discret sub etichetă: „Anularea a fost refuzată: …”.
 */
export type Eticheta = { text: string; ton: Ton; detaliu?: string; nota?: string };

export const textEticheta = (e: Eticheta) => (e.detaliu ? `${e.text} · ${e.detaliu}` : e.text);

/**
 * Când expiră o propunere: mereu ora serii („expiră la 21:40”), iar când ceasul serii se știe, merge și are viteză,
 * și timpul real rămas omului: minutele serii împărțite la viteză, ca la 72× să nu scrie 72 de minute când omul are
 * un minut. Sub 90 de secunde reale în secunde, altfel în minute întregi, rotunjite în jos. Ceasul oprit: „ceasul
 * serii stă”. Termenul trecut, cât serverul nu a spus altceva: „acum”.
 */
export function textExpira(laMs: number, ceas: CeasSerii | null): string {
  const la = `expiră la ${oraLocala(laMs)}`;
  if (!ceas || !Number.isFinite(ceas.acumMs)) return la;
  if (!ceas.merge) return `${la} · ceasul serii stă`;
  if (!Number.isFinite(ceas.viteza) || ceas.viteza <= 0) return la;
  const sec = (laMs - ceas.acumMs) / ceas.viteza / 1000;
  if (sec <= 0) return `${la} · acum`;
  return sec < 90 ? `${la} · în circa ${Math.ceil(sec)} s` : `${la} · în circa ${Math.floor(sec / 60)} min`;
}

/** Eticheta unei stări, din acțiunile aflate în ea (cel puțin una). `ceas` este ceasul serii, pus la zi în pagină. */
function etichetaStare(stare: StareActiune, actiuni: Actiune[], ceas: CeasSerii | null): Eticheta {
  switch (stare) {
    case "propusa": {
      // Un termen care nu e un număr finit se tratează ca lipsă; cu mai multe, cel mai apropiat.
      const termene = actiuni.flatMap((a) => (a.expiraLaMs !== undefined && Number.isFinite(a.expiraLaMs) ? [a.expiraLaMs] : []));
      if (termene.length === 0) return { text: "Așteaptă acceptul", ton: "accent" };
      return { text: "Așteaptă acceptul", ton: "accent", detaliu: textExpira(Math.min(...termene), ceas) };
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

export const etichetaActiune = (a: Actiune, ceas: CeasSerii | null = null): Eticheta => etichetaStare(a.stare, [a], ceas);

/** Eticheta de pe cardul unei decizii: starea care are întâietate sau felul deciziei, când nu are acțiuni. */
export function eticheta(d: Decizie, ceas: CeasSerii | null = null): Eticheta {
  if (d.negasita) return { text: TEXT_NEGASITA, ton: "eroare" };
  if (d.fel === "fara_actiune") return { text: "Nicio acțiune", ton: "discret" };
  if (d.fel === "intrebare") return { text: "Agentul întreabă", ton: "discret" };
  const stare = stareDecizie(d);
  if (!stare) return { text: "Nicio acțiune", ton: "discret" };
  return etichetaStare(
    stare,
    d.actiuni.filter((a) => a.stare === stare),
    ceas,
  );
}

/** O comandă a primit 404: serverul nu mai are decizia. */
export const TEXT_NEGASITA = "Decizia nu mai există pe server.";

export type Butoane = { accepta: boolean; respinge: boolean; anuleaza: boolean };

/** Ce poate face omul cu o decizie: acceptă sau respinge o propunere, anulează ce s-a aplicat, dacă serverul mai permite. */
export function butoane(d: Decizie): Butoane {
  const stare = d.fel === "actiune" && !d.negasita ? stareDecizie(d) : null;
  return {
    accepta: stare === "propusa",
    respinge: stare === "propusa",
    anuleaza: stare === "aplicata" && d.actiuni.some((a) => a.stare === "aplicata" && a.sePoateAnula),
  };
}

/** Eticheta datelor simulate din inspector: vine din `Decision.simulated` al fiecărei decizii. */
export const etichetaSimulat = (d: Decizie): string | null => (d.simulat ? "Date simulate" : null);

/** Numele locului din prima acțiune care are unul. */
export const locDecizie = (d: Decizie): string | null => d.actiuni.find((a) => a.loc)?.loc?.nume ?? null;

export type Filtru = "toate" | "asteapta";

const asteapta = (d: Decizie) => d.fel === "actiune" && !d.negasita && stareDecizie(d) === "propusa";

export const filtreaza = (decizii: Decizie[], filtru: Filtru): Decizie[] => (filtru === "toate" ? decizii : decizii.filter(asteapta));

export const numarAsteapta = (decizii: Decizie[]): number => decizii.filter(asteapta).length;

export { textAngajati, UNITATE_LIPSA };
export const textOameni = (n: number) => plural(n, "om", "oameni");

/** Unitățile cifrelor despre angajați; ele se colorează cu violetul angajaților. */
export const esteAngajati = (unitate?: string) => unitate === "angajați" || unitate === UNITATE_LIPSA;

/**
 * Cifra pe care o vede omul: o cifră despre vizitatori sub 10 (în valoare absolută) devine ascunsă, chiar dacă serverul
 * o trimite, ca să nu apară niciodată un grup mai mic de 10 persoane; un număr care nu e finit devine lipsă, iar −0
 * devine 0. Un număr negativ finit rămâne cifră: contractul are cifre cu semn (o lipsă de angajați negativă înseamnă
 * angajați în plus, o schimbare a ocupării poate scădea), deci intră în verdict; se arată cu minus, în afară de lipsa
 * de angajați, care se scrie „N în plus”.
 * Regula celor 10 ține de `vizitatori`, nu de unitate: „5 persoane” e la fel de ascuns ca „5”.
 */
export function vizibila(c: Cifra, vizitatori: boolean): Cifra {
  if (c.fel !== "valoare") return c;
  if (!Number.isFinite(c.n)) return { fel: "lipsa" };
  const marime = Math.abs(c.n);
  if (vizitatori && marime > 0 && marime < 10) return { fel: "ascuns" };
  return c.n === 0 ? { fel: "valoare", n: 0 } : c;
}

/** Culoarele de la porți: „1 culoar”, „2 culoare”, „20 de culoare”. */
export const textCuloare = (n: number) => plural(n, "culoar", "culoare");

/**
 * O cifră cu unitatea ei, cum se arată omului, după `vizibila`. Unitățile: „angajați”, „oameni” și „culoare” cu plural,
 * lipsa de angajați cu „în plus” în loc de minus („6 angajați în plus”), „s” ca
 * durată, „%” lipit de număr, „raport” (o parte din 1) ca procent; orice altă unitate se scrie după număr.
 */
export function textValoare(c: Cifra, unitate: string | undefined, vizitatori: boolean): string {
  const v = vizibila(c, vizitatori);
  if (v.fel !== "valoare") return textCifra(v);
  const n = v.n;
  switch (unitate) {
    case "angajați":
      return textAngajati(n);
    case UNITATE_LIPSA:
      return n < 0 ? `${textAngajati(-n)} în plus` : textAngajati(n);
    case "oameni":
      return textOameni(n);
    case "s":
      return textSecunde(n);
    case "culoare":
      return textCuloare(n);
    case "%":
      return `${numarCuSemn(n)}%`;
    case "raport":
      return `${numarCuSemn(procentIntreg(n))}%`;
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
  /**
   * Doar când serverul spune ce sens e mai bun și ambele cifre văzute de om sunt numere. Se judecă pe cifrele afișate:
   * două texte la fel („94% → 94%”) dau „la fel”, oricât ar diferi cifrele brute.
   */
  sens: "mai bine" | "mai rău" | "la fel" | null;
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
    const inainte = textValoare(x.inainte, x.unitate, x.vizitatori);
    const dupa = textValoare(x.dupa, x.unitate, x.vizitatori);
    let sens: RandText["sens"] = null;
    if (x.maiBine && inainteV.fel === "valoare" && dupaV.fel === "valoare") {
      // Formatarea e monotonă (rotunjiri, tăieri), deci două texte diferite au aceeași ordine ca cifrele brute.
      if (inainte === dupa) sens = "la fel";
      else sens = dupaV.n < inainteV.n === (x.maiBine === "scade") ? "mai bine" : "mai rău";
    }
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

/** Mesajul unei comenzi eșuate și revizia deciziei de atunci, dacă se știe. */
export type EroareComanda = { mesaj: string; revizie?: number };
export type RegistruZbor = { inZbor: Record<string, Comanda>; erori: Record<string, EroareComanda> };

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
    erori:
      raspuns.ok || raspuns.anulat
        ? fara(r.erori, decizieId)
        : { ...r.erori, [decizieId]: { mesaj: raspuns.mesaj, ...(raspuns.revizie !== undefined && { revizie: raspuns.revizie }) } },
  };
}

/**
 * Mesajul de arătat lângă butoanele unei decizii: al ultimei comenzi eșuate, cât decizia nu are o revizie mai nouă decât
 * cea de la eșec. O revizie mai nouă (pe flux sau la punerea la zi) e starea serverului de acum, iar mesajul ar fi vechi.
 */
export function eroareDecizie(r: RegistruZbor, d: Pick<Decizie, "id" | "revizie">): string | null {
  const e = r.erori[d.id];
  if (!e) return null;
  if (e.revizie !== undefined && d.revizie !== undefined && d.revizie > e.revizie) return null;
  return e.mesaj;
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
