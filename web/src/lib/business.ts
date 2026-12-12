// Pagina de business: engagement-ul zonelor (din API, măsurat pe telefoane) și al standurilor (din senzorii virtuali
// de coadă ai simulatorului). Doar calcule pure, ca aceleași cifre să poată fi verificate de mână.
import type { components } from "./api/schema";

type Scheme = components["schemas"];
type Json = Record<string, unknown>;

export type Stand = {
  id: string;
  nume: string;
  categorie: string;
  /** `queue`: o coadă servită; `interest`: un loc la care lumea doar se oprește. */
  mod: "queue" | "interest";
  zona: string;
  brand: string | null;
  coada: number;
  /** Așteptarea de acum, în secunde. */
  asteptare: number;
  /** Serviți sau opriți în toată seara. */
  opriri: number;
  opriri30: number;
  /** Au plecat de la coadă din cauza așteptării. */
  pierduti: number;
  /** Vizitatorii pentru care standul e cel mai apropiat de felul lui. */
  aproape: number;
  deschis: boolean;
};

export type Categorie = {
  id: string;
  nume: string;
  mod: "queue" | "interest";
  senzori: number;
  coada: number;
  opriri: number;
  opriri30: number;
  pierduti: number;
  asteptare: number;
  asteptareMaxima: number;
};

export type ParteStanduri =
  | {
      stare: "ok";
      /** Ora serii din simulator, „21:40”. */
      ora: string | null;
      ruleaza: boolean;
      opriri: number;
      pierduti: number;
      coada: number;
      ceaMaiLunga: { id: string; secunde: number } | null;
      categorii: Categorie[];
      lista: Stand[];
    }
  | { stare: "fara-senzori" }
  | { stare: "fara-simulator" };

export type ParteZone =
  | { stare: "ok"; clock: Scheme["Clock"] | null; occupancy: Scheme["Occupancy"] | null; dwell: Scheme["Dwell"] | null }
  | { stare: "fara-server" };

/** Răspunsul `GET /api/server/business`: fiecare parte poate lipsi separat. */
export type Business = { zone: ParteZone; standuri: ParteStanduri };

const nr = (x: unknown) => (typeof x === "number" && Number.isFinite(x) ? x : 0);
const text = (x: unknown) => (typeof x === "string" ? x : "");
const mod = (x: unknown) => (x === "interest" ? "interest" : "queue");

const faraDiacritice = (s: string) => s.normalize("NFD").replace(/\p{Diacritic}/gu, "").toLowerCase();

/** Mai multe standuri cu același nume („Bar”) se deosebesc prin coada id-ului din hartă: „Bar 12”, „Toaletă nord”. */
function numeUnic(nume: string, poi: string, comun: boolean) {
  const coada = poi.split("-").pop() ?? "";
  if (!comun || !coada) return nume;
  if (/^\d+$/.test(coada)) return `${nume} ${Number(coada)}`;
  return faraDiacritice(nume).split(/[^a-z0-9]+/).includes(coada) ? nume : `${nume} ${coada}`;
}

/** Senzorii din `hello.map.queue_sensors`, uniți cu rândurile lor din `status.sensors.rows`. */
export function standuriDin(senzori: unknown[], stare: Json): ParteStanduri {
  const s = stare.sensors as Json | undefined;
  const randuri = Array.isArray(s?.rows) ? (s.rows as unknown[]) : [];
  if (!s || senzori.length === 0 || randuri.length === 0) return { stare: "fara-senzori" };
  const cate = new Map<string, number>();
  for (const q of senzori as Json[]) cate.set(text(q.name), (cate.get(text(q.name)) ?? 0) + 1);
  const lista = senzori.flatMap((brut, i): Stand[] => {
    const q = brut as Json;
    const r = randuri[i];
    if (!Array.isArray(r) || !text(q.id)) return [];
    return [
      {
        id: text(q.id),
        nume: numeUnic(text(q.name) || text(q.id), text(q.poi_id), (cate.get(text(q.name)) ?? 0) > 1),
        categorie: text(q.category),
        mod: mod(q.mode),
        zona: text(q.zone_id),
        brand: text(q.brand) || null,
        coada: nr(r[0]),
        asteptare: nr(r[1]),
        opriri: nr(r[2]),
        opriri30: nr(r[3]),
        pierduti: nr(r[4]),
        aproape: nr(r[5]),
        deschis: r[7] !== 0,
      },
    ];
  });
  const categorii = (Array.isArray(s.kinds) ? (s.kinds as Json[]) : []).map(
    (k): Categorie => ({
      id: text(k.id),
      nume: text(k.label) || text(k.id),
      mod: mod(k.mode),
      senzori: nr(k.sensors),
      coada: nr(k.queue),
      opriri: nr(k.served),
      opriri30: nr(k.served_30m),
      pierduti: nr(k.abandoned),
      asteptare: nr(k.wait_s),
      asteptareMaxima: nr(k.max_wait_s),
    }),
  );
  const ceas = stare.clock as Json | undefined;
  const lunga = s.longest as Json | null | undefined;
  return {
    stare: "ok",
    ora: text(ceas?.local) || null,
    ruleaza: ceas?.running === true && ceas?.finished !== true,
    opriri: nr(s.served),
    pierduti: nr(s.abandoned),
    coada: nr(s.queue),
    ceaMaiLunga: lunga && text(lunga.id) ? { id: text(lunga.id), secunde: nr(lunga.wait_s) } : null,
    categorii,
    lista,
  };
}

// ——— Formate ———

export const numar = (n: number) => Math.round(n).toLocaleString("ro-RO");
/** 0,342 -> „34%”; sub 10%, cu o zecimală, ca diferențele mici să nu dispară. */
export const procent = (parte: number) =>
  `${(parte * 100).toLocaleString("ro-RO", { maximumFractionDigits: parte > 0 && parte < 0.1 ? 1 : 0 })}%`;
/** 725 -> „12 min”; 3900 -> „1 h 05 min”; sub un minut, în secunde. */
export function durata(secunde: number) {
  if (secunde < 60) return `${Math.round(secunde)} s`;
  const min = Math.round(secunde / 60);
  return min < 60 ? `${min} min` : `${Math.floor(min / 60)} h ${String(min % 60).padStart(2, "0")} min`;
}

// ——— Zone ———

export type RandZona = {
  id: string;
  nume: string;
  tip: string;
  bilet: boolean;
  /** Vizitele vin de la 1–9 telefoane: serverul nu dă cifrele, iar pagina nu le reface. */
  ascuns: boolean;
  vizite: number | null;
  telefoane: number | null;
  /** Oameni estimați: telefoanele cu cel puțin o vizită, înmulțite cu factorul de scalare; `null` fără factor. */
  vizitatori: number | null;
  medie: number | null;
  mediana: number | null;
  /** Toate secundele petrecute în zonă: vizite × durata medie. */
  timp: number | null;
  /** Partea zonei din timpul petrecut de public în zonele cu cifre vizibile. */
  parte: number | null;
  /** Oameni în zonă acum: `null` ascuns, `undefined` când serverul nu dă cifra. */
  acum: number | null | undefined;
  incarcare: number | null;
  tendinta: "up" | "down" | "flat" | null;
};

const TIPURI: Record<string, string> = { promenade: "promenadă", stage: "scenă", bar: "bar", stand: "standuri", attraction: "atracție" };
export const tipZona = (tip: string) => TIPURI[tip] ?? tip;

/** Câți oameni reprezintă un telefon: oamenii din incintă împărțiți la telefoanele din incintă; `null` când nu se poate ști. */
export function factorScalare(o: Scheme["Occupancy"] | null): number | null {
  const t = o?.inside.total;
  if (!t || t.hidden || t.people === undefined || t.devices === undefined || t.devices < 10) return null;
  return t.people / t.devices;
}

export function randuriZone(dwell: Scheme["Dwell"] | null, occupancy: Scheme["Occupancy"] | null): RandZona[] {
  const factor = factorScalare(occupancy);
  const iduri = [...new Set([...(dwell?.zones ?? []), ...(occupancy?.zones ?? [])].map((z) => z.zone_id))];
  const randuri = iduri.map((id): RandZona => {
    const d = dwell?.zones.find((z) => z.zone_id === id);
    const o = occupancy?.zones.find((z) => z.zone_id === id);
    const ascuns = d?.hidden ?? false;
    const vizite = d && !ascuns ? (d.visits ?? null) : null;
    const medie = d && !ascuns ? (d.avg_seconds ?? null) : null;
    const telefoane = d && !ascuns ? (d.devices ?? null) : null;
    const acum = o?.people.total;
    return {
      id,
      nume: o?.name ?? d?.name ?? id,
      tip: o?.zone_type ?? d?.zone_type ?? "",
      bilet: o?.requires_ticket ?? false,
      ascuns,
      vizite,
      telefoane,
      vizitatori: telefoane !== null && factor !== null ? Math.round(telefoane * factor) : null,
      medie,
      mediana: d && !ascuns ? (d.median_seconds ?? null) : null,
      // Zero vizite înseamnă zero timp; vizite fără durată medie rămân necunoscute.
      timp: vizite === 0 ? 0 : vizite !== null && medie !== null ? vizite * medie : null,
      parte: null,
      acum: !acum ? undefined : acum.hidden ? null : (acum.people ?? undefined),
      incarcare: acum && !acum.hidden ? (o?.load ?? null) : null,
      tendinta: o?.trend ?? null,
    };
  });
  const total = randuri.reduce((s, r) => s + (r.timp ?? 0), 0);
  return randuri.map((r) => ({ ...r, parte: r.timp !== null && total > 0 ? r.timp / total : null }));
}

/** Durata medie a unei vizite, peste toate zonele cu cifre vizibile, ponderată cu numărul de vizite. */
export function timpMediuInZone(zone: RandZona[]) {
  const cu = zone.filter((z) => z.timp !== null && z.vizite);
  const vizite = cu.reduce((s, z) => s + (z.vizite ?? 0), 0);
  return vizite > 0 ? { secunde: cu.reduce((s, z) => s + (z.timp ?? 0), 0) / vizite, vizite, zone: cu.length } : null;
}

// ——— Standuri ———

export type Grupare = "locatie" | "brand" | "zona";

export type RandStand = {
  cheie: string;
  nume: string;
  /** Textul mic de sub nume. */
  detaliu: string;
  /** Câte locații adună rândul; 1 în vederea pe locație. */
  locatii: number;
  deschise: number;
  opriri: number;
  opriri30: number;
  coada: number;
  /** `null` când în rând nu e nicio coadă servită: acolo lumea doar se oprește. */
  pierduti: number | null;
  rata: number | null;
  asteptare: number | null;
  /** Pentru căutare. */
  cauta: string;
};

export const PRAG_PIERDERE = 0.2;
export const FARA_BRAND = "Fără brand";

/** Pierduți împărțit la toți cei care s-au așezat la coadă; `null` când nu a venit nimeni. */
export const rataPierdere = (pierduti: number, serviti: number) => (pierduti + serviti > 0 ? pierduti / (pierduti + serviti) : null);

function aduna(cheie: string, nume: string, detaliu: string, membri: Stand[], cauta: string): RandStand {
  const cozi = membri.filter((m) => m.mod === "queue");
  const suma = (lista: Stand[], f: (s: Stand) => number) => lista.reduce((n, s) => n + f(s), 0);
  const pierduti = suma(cozi, (s) => s.pierduti);
  return {
    cheie,
    nume,
    detaliu,
    locatii: membri.length,
    deschise: membri.filter((m) => m.deschis).length,
    opriri: suma(membri, (s) => s.opriri),
    opriri30: suma(membri, (s) => s.opriri30),
    coada: suma(membri, (s) => s.coada),
    pierduti: cozi.length > 0 ? pierduti : null,
    // Rata se reface din sume, doar pe cozile servite: opririle de la activări nu sunt clienți la rând.
    rata: cozi.length > 0 ? rataPierdere(pierduti, suma(cozi, (s) => s.opriri)) : null,
    asteptare: cozi.length > 0 ? Math.max(...cozi.map((s) => s.asteptare)) : null,
    cauta: faraDiacritice(cauta),
  };
}

export function randuriStanduri(
  lista: Stand[],
  grupare: Grupare,
  categorie: string | null,
  cautare: string,
  numeZona: (id: string) => string,
  numeCategorie: (id: string) => string,
): RandStand[] {
  const alese = categorie === null ? lista : lista.filter((s) => s.categorie === categorie);
  let randuri: RandStand[];
  if (grupare === "locatie") {
    randuri = alese.map((s) =>
      aduna(
        s.id,
        s.nume,
        [s.brand, numeZona(s.zona)].filter(Boolean).join(" · "),
        [s],
        `${s.nume} ${s.brand ?? ""} ${numeZona(s.zona)} ${numeCategorie(s.categorie)}`,
      ),
    );
  } else {
    const grupuri = new Map<string, Stand[]>();
    for (const s of alese) {
      const cheie = grupare === "brand" ? (s.brand ?? FARA_BRAND) : s.zona;
      grupuri.set(cheie, [...(grupuri.get(cheie) ?? []), s]);
    }
    randuri = [...grupuri].map(([cheie, membri]) => {
      const nume = grupare === "brand" ? cheie : numeZona(cheie);
      const feluri = [...new Set(membri.map((m) => numeCategorie(m.categorie)))];
      const zone = [...new Set(membri.map((m) => numeZona(m.zona)))];
      const detaliu = grupare === "brand" ? (zone.length <= 2 ? zone.join(", ") : `${zone.length} zone`) : feluri.join(", ");
      return aduna(cheie, nume, detaliu, membri, `${nume} ${zone.join(" ")} ${feluri.join(" ")}`);
    });
  }
  const cuvinte = faraDiacritice(cautare).split(/\s+/).filter(Boolean);
  return cuvinte.length === 0 ? randuri : randuri.filter((r) => cuvinte.every((c) => r.cauta.includes(c)));
}

// ——— Ce merită știut ———

/** Cel mult patru propoziții, fiecare cu cifra ei; niciuna fără date în spate. */
export function deStiut(zone: RandZona[], standuri: ParteStanduri | null, numeZona: (id: string) => string): string[] {
  const fraze: string[] = [];
  const lista = standuri?.stare === "ok" ? standuri.lista : [];

  // 1. Standul care pierde cei mai mulți clienți la coadă, dintre cele la care au ajuns cel puțin 50 de oameni.
  const cuRata = lista
    .filter((s) => s.mod === "queue" && s.opriri + s.pierduti >= 50)
    .map((s) => ({ s, rata: rataPierdere(s.pierduti, s.opriri) ?? 0 }))
    .sort((a, b) => b.rata - a.rata)[0];
  if (cuRata && cuRata.rata >= PRAG_PIERDERE) {
    const { s, rata } = cuRata;
    fraze.push(
      `${s.nume} (${numeZona(s.zona)}) pierde ${procent(rata)} din clienți la coadă: ${numar(s.pierduti)} din ${numar(s.opriri + s.pierduti)}. ` +
        `Așteptarea de acum: ${durata(s.asteptare)}.`,
    );
  }

  // 2. Un stand închis lângă care e public.
  const inchis = lista.filter((s) => !s.deschis && s.aproape >= 10).sort((a, b) => b.aproape - a.aproape)[0];
  if (inchis) {
    fraze.push(`${inchis.nume} (${numeZona(inchis.zona)}) este închis, deși ${numar(inchis.aproape)} vizitatori îl au acum cel mai aproape.`);
  }

  // 3. Zona cu cea mai mare parte din timpul publicului.
  const cuParte = zone.filter((z) => z.parte !== null && z.parte > 0).sort((a, b) => (b.parte ?? 0) - (a.parte ?? 0))[0];
  if (cuParte && cuParte.vizite !== null && cuParte.medie !== null) {
    fraze.push(
      `${cuParte.nume} adună ${procent(cuParte.parte ?? 0)} din timpul petrecut de public în zone: ${numar(cuParte.vizite)} vizite ` +
        `a câte ${durata(cuParte.medie)} în medie.`,
    );
  }

  // 4. Zona care ține lumea cel mai mult; sub 10 vizite, media nu spune nimic.
  const tine = zone.filter((z) => z.medie !== null && (z.vizite ?? 0) >= 10).sort((a, b) => (b.medie ?? 0) - (a.medie ?? 0))[0];
  if (tine && tine.medie !== null && tine.id !== cuParte?.id) {
    fraze.push(
      `${tine.nume} ține lumea cel mai mult: ${durata(tine.medie)} în medie la o vizită` +
        (tine.mediana !== null ? `, jumătate dintre vizite trec de ${durata(tine.mediana)}.` : "."),
    );
  }

  // 5. Brandul cu cele mai multe opriri.
  const branduri = new Map<string, { opriri: number; locatii: number }>();
  for (const s of lista) {
    if (!s.brand) continue;
    const b = branduri.get(s.brand) ?? { opriri: 0, locatii: 0 };
    branduri.set(s.brand, { opriri: b.opriri + s.opriri, locatii: b.locatii + 1 });
  }
  const brand = [...branduri].sort((a, b) => b[1].opriri - a[1].opriri)[0];
  if (brand && brand[1].opriri >= 10) {
    const [nume, { opriri, locatii }] = brand;
    fraze.push(`${nume} are cele mai multe opriri dintre branduri: ${numar(opriri)} în seara asta, ${locatii === 1 ? "într-o locație" : `în ${locatii} locații`}.`);
  }

  return fraze.slice(0, 4);
}

// ——— CSV ———

/** CSV pentru Excel în română: punct și virgulă între coloane, iar BOM-ul îl pune cel care salvează. */
export function csv(antet: string[], randuri: (string | number | null)[][]) {
  const celula = (c: string | number | null) => {
    const t = c === null ? "" : String(c);
    return /[";\n\r]/.test(t) ? `"${t.replace(/"/g, '""')}"` : t;
  };
  return [antet, ...randuri].map((r) => r.map(celula).join(";")).join("\r\n") + "\r\n";
}

/** 0,342 -> „34,2”, pentru coloanele de procente din CSV. */
export const procentCsv = (parte: number | null) => (parte === null ? null : (Math.round(parte * 1000) / 10).toLocaleString("ro-RO", { useGrouping: false }));
/** Secunde -> minute cu o zecimală. */
export const minuteCsv = (secunde: number | null) => (secunde === null ? null : (Math.round(secunde / 6) / 10).toLocaleString("ro-RO", { useGrouping: false }));
