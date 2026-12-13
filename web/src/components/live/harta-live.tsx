"use client";

import NumberFlow from "@number-flow/react";
import { memo, useEffect, useRef, useState } from "react";
import type { Map as HartaGL } from "maplibre-gl";
import type { GeoJSONSource } from "maplibre-gl";
import { ChevronRight, DoorClosed, DoorOpen, FlaskConical, Lock, Maximize, Minus, Plus, Radio, Smartphone } from "lucide-react";
import {
  CATEGORII, CENTRE, STRATURI_DOAR_INCINTA, STRATURI_DRUM, adaugaInele, benziInele, cate, creeazaHarta, culoare, incadreaza,
  incadreazaDrum, pictograma,
} from "@/components/panou/harta";
import { Button } from "@/components/ui/button";
import { type CategoriePunct, PORTI, PUNCTE_INTERES, type Punct, ZONE, ZONE_APROPIERE, type ZonaId, elemente } from "@/lib/harta";
import { INELE_DRUM, INTRARE, type Inele, LATIME_INEL, PRAGURI, cifra, km, laDistanta, pragul, spre, useInele } from "@/lib/inele";
import { intensitate, nivel } from "@/lib/incarcare";
import { pozitieInsigna, scurtAgent, textAgent, textAgentLa } from "@/lib/agent/harta";
import { ANUNT_MS, type Marioneta, type Ocupare, type PunctLive, type Senzor, type Sosire } from "@/lib/live";
import { oameniAcum, useOameni } from "@/lib/oameni";
import type { Alegere, Selectie, StareSim, Transformare } from "@/lib/simulator";
import { MUTARE_ETICHETA, NOTA_ASCUNSE, alinieriDeIncercat, cutieEticheta, grupeApropiere, locEticheta, spreIntrari } from "@/lib/spre-intrari";
import { cn } from "@/lib/utils";

const ALUNECARE_MS = 900;
const PULS_MS = 1400;
/** Cât se așteaptă ca telefonul să ajungă unde a fost lăsat, înainte să fie arătat unde este de fapt. */
const ASTEPTARE_MS = 15_000;
/** Eticheta telefonului stă sub punctul lui, ca să nu acopere cifra zonei. */
const SUB_PUNCT = 48;
/** Sub atâția pixeli, o apăsare e un clic, nu o mutare. */
const PRAG_TRAGERE = 6;
const TARIE = { multi: 1, cativa: 0.45, plecare: 0.35 };
const CONTUR = new Map(ZONE.map((z) => [z.id, z.contur]));
const ALEI = new Map(elemente("path").map((a) => [a.properties.id, a.geometry.coordinates]));
/** Cât de aproape de o poartă trebuie apăsat, în pixeli, ca locul ales să fie poarta. */
const LANGA_POARTA = 22;
/** Mai aproape de intrare de atât, un telefon lăsat pe harta drumului este în incintă, nu pe un inel. */
const RAZA_INCINTA = 400;
/** Nu știm din ce parte vine un telefon: până e tras undeva, stă sub intrare, ca să nu acopere cifrele inelelor. */
const EVANTAI = [0, 40, -40, 80, -80];
/** Numele intrărilor din hartă, pentru rândurile „Spre intrări” și etichetele zonelor de apropiere. */
const NUME_PORTI = new Map(PORTI.map((g) => [g.id, g.nume]));
/** Zonele de apropiere ale fiecărei intrări: o singură etichetă pe intrare, oricâte zone ar avea. */
const GRUPE_APROPIERE = new Map(grupeApropiere(ZONE_APROPIERE).map((g) => [g.poarta, g.colturi]));
const VEDERI = [
  { id: "incinta", nume: "Incintă" },
  { id: "drum", nume: "Drum" },
] as const;

/** Ce puncte arată harta: toți oamenii din simulare sau doar telefoanele care au aplicația. */
const PUNCTE = [
  { id: "toti", nume: "Toți oamenii din simulare" },
  { id: "telefoane", nume: "Doar telefoanele cu aplicația" },
] as const;
/** Cu atât peste încadrarea de pornire apar numele punctelor de interes, lângă pictograme. */
const ZOOM_NUME = 1.5;
const NUME_PUNCT = new Map(PUNCTE_INTERES.map((p) => [p.id, p.nume]));

type Pata = { bilet: HTMLCanvasElement; promenada: HTMLCanvasElement; margine: number };
type Alunecare = { de: Punct; la: Punct; inceput: number; bilet: boolean; marioneta?: string };
type Puls = { zona: ZonaId; inceput: number; fel: "multi" | "cativa" | "plecare" };
type Tragere = { x: number; y: number; dx: number; dy: number; deX: number; deY: number; pointer: number; pornita: boolean };

const unde = ({ de, la, inceput }: Alunecare, acum: number): Punct => {
  const t = Math.min(1, (acum - inceput) / ALUNECARE_MS);
  return [de[0] + (la[0] - de[0]) * t, de[1] + (la[1] - de[1]) * t];
};
const aproape = (a: Punct, b: Punct) => Math.hypot((a[0] - b[0]) * 80_000, (a[1] - b[1]) * 111_000) < 15;
const coordonate = (m: Marioneta): Punct | undefined => m.target && [m.target.lon, m.target.lat];

/** „+3”: angajații trimiși de agent la un loc, ca o insignă de număr, în violetul angajaților, plată. */
const INSIGNA = "rounded-full bg-angajat px-1.5 text-xs leading-4 font-semibold whitespace-nowrap text-background tabular-nums";

export const HartaLive = memo(function HartaLive({
  puncte,
  ocupare,
  sosiri,
  plecari,
  marionete,
  ales,
  onAlege,
  onMuta,
  senzori,
  sim,
  selectie,
  onSelectie,
  alegere,
  agent,
  laPoarta,
}: {
  puncte: PunctLive[];
  ocupare: Ocupare | null;
  sosiri: Sosire[];
  plecari: { id: number; zona: ZonaId }[];
  marionete: Marioneta[];
  ales: ZonaId | null;
  /** Zona de sub telefonul tras; lipsește, ca `onMuta`, acolo unde telefoanele doar se văd. */
  onAlege?: (zona: ZonaId | null) => void;
  /** Fără ea, telefoanele echipei se văd cu nume, dar nu pot fi trase: se mută doar din Urmărire. */
  onMuta?: (m: Marioneta, pct: Punct) => Promise<boolean>;
  senzori: Senzor[];
  /** Ce adaugă simulatorul pe hartă, cât este conectat. */
  sim: { stare: StareSim; personal: [number, number, number][]; loc: Transformare } | null;
  selectie: Selectie | null;
  onSelectie: (s: Selectie | null) => void;
  alegere: Alegere | null;
  /** Angajații trimiși de agent, pe locuri; doar cu secțiunea „Agent” pornită. Fără ea, harta nu arată nimic în plus. */
  agent?: { selectie: Selectie; n: number }[];
  /** Duce la cardul de personal al unei porți din „Agent”; doar cu secțiunea pornită. Fără ea, rândurile sunt text. */
  laPoarta?: (poarta: string) => void;
}) {
  const container = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const etichete = useRef(new Map<ZonaId, HTMLElement>());
  const butoane = useRef(new Map<string, HTMLElement>());
  /** Insignele agentului de lângă cercurile porților. */
  const insigne = useRef(new Map<string, HTMLElement>());
  const [harta, setHarta] = useState<HartaGL | null>(null);
  const [eroare, setEroare] = useState(false);
  // Toate chioșcurile, activările și serviciile se văd din start, ca pe harta simulării; o categorie le alege
  // doar pe ale ei, iar „Toate” apăsat a doua oară le ascunde, când acoperă oamenii.
  const [categorie, setCategorie] = useState<CategoriePunct | "toate" | null>("toate");
  const [punct, setPunct] = useState<(typeof PUNCTE_INTERES)[number] | null>(null);
  const categorii = useRef(new Map<CategoriePunct, HTMLElement>());
  // Ce se schimbă la fiecare cadru stă în afara stării React.
  const miscare = useRef(new Map<string, Alunecare>());
  const pulsuri = useRef<Puls[]>([]);
  const trase = useRef(new Map<string, Tragere>());
  const ultimulPuls = useRef(-1);
  const asteptare = useRef(new Map<string, { pct: Punct; pana: number; dupa: number; inel?: number }>());
  // Incinta sau drumul spre ea, cu inelele de distanță. Cât se alege un loc pentru simulator, rămâne incinta.
  const [vedere, setVedere] = useState<(typeof VEDERI)[number]["id"]>("incinta");
  const drum = INELE_DRUM && vedere === "drum" && !alegere;
  const stareInele = useInele(drum);
  const inele = stareInele.fel === "ok" ? stareInele.inele : null;
  const peDrum = useRef({ drum, telefoane: new Map<string, Inele["puppets"][number]>() });
  const fostDrum = useRef(false);
  /** Direcția în care a fost lăsat ultima oară fiecare telefon; serverul știe doar distanța. */
  const directii = useRef(new Map<string, number>());
  const eticheteInele = useRef(new Map<number, HTMLElement>());
  const eticheteApropiere = useRef(new Map<string, HTMLElement>());
  // Publicul pe drum spre fiecare intrare, doar când serverul îl dă (harta are zone de apropiere).
  const intrari = spreIntrari(inele, NUME_PORTI);
  const numeIntrare = (id: string) => intrari?.porti.find((p) => p.id === id)?.nume ?? NUME_PORTI.get(id) ?? id;
  useEffect(() => {
    peDrum.current = { drum, telefoane: new Map(drum ? inele?.puppets.map((p) => [p.device_id, p]) : []) };
  }, [drum, inele]);
  const etichetePorti = useRef(new Map<string, HTMLElement>());
  const lista = useRef(marionete);
  // Toți oamenii din simulare, cât simulatorul îi trimite; altfel, sau la cerere, doar telefoanele cu aplicația.
  const suntOameni = useOameni();
  const [felPuncte, setFelPuncte] = useState<(typeof PUNCTE)[number]["id"]>("toti");
  const toti = suntOameni && felPuncte === "toti";
  const deDesenat = useRef({ sim, selectie, toti, categorie });
  /** Ceva s-a schimbat pe hartă sau în pagină: etichetele se așază din nou la următorul cadru. */
  const murdar = useRef(true);
  /** Zoomul la care complexul umple cadrul; mărimea punctelor și numele se raportează la el. */
  const zoomCadru = useRef(0);
  useEffect(() => {
    murdar.current = true;
  });
  const laClic = useRef<(x: number, y: number, pct: Punct) => void>(() => {});
  useEffect(() => {
    lista.current = marionete;
    for (const m of marionete) {
      // O mutare mai nouă, din listă sau din alt panou, bate locul unde fusese lăsat telefonul.
      const a = asteptare.current.get(m.device_id);
      const tinta = coordonate(m);
      if (a && tinta && m.sequence > a.dupa + 1) asteptare.current.set(m.device_id, { ...a, pct: tinta, dupa: m.sequence - 1 });
    }
  }, [marionete]);
  useEffect(() => {
    deDesenat.current = { sim, selectie, toti, categorie };
  }, [sim, selectie, toti, categorie]);

  useEffect(() => {
    let inchis = false;
    let h: HartaGL | null = null;
    creeazaHarta(container.current!)
      .then((noua) => {
        h = noua;
        if (inchis) return noua.remove();
        noua.touchZoomRotate.disableRotation();
        noua.keyboard.disableRotation();
        noua.on("resize", () => {
          (peDrum.current.drum ? incadreazaDrum : incadreaza)(noua);
          if (!peDrum.current.drum) zoomCadru.current = noua.getZoom();
        });
        noua.on("move", () => (murdar.current = true));
        noua.on("click", (e) => laClic.current(e.point.x, e.point.y, e.lngLat.toArray() as Punct));
        noua.on("load", async () => {
          for (const [id, buton] of categorii.current) {
            const imagine = await pictograma(buton.querySelector("svg")!);
            if (inchis) return;
            noua.addImage(id, imagine, { pixelRatio: 2 });
          }
          adaugaInele(noua);
          incadreaza(noua);
          zoomCadru.current = noua.getZoom();
          setHarta(noua);
        });
      })
      .catch(() => !inchis && setEroare(true));
    return () => {
      inchis = true;
      h?.remove();
      setHarta(null);
    };
  }, []);

  useEffect(() => {
    if (!harta || !ocupare) return;
    for (const z of ocupare.zones)
      harta.setFeatureState(
        { source: "zone", id: z.zone_id },
        {
          culoare: culoare(z.load === undefined ? "prezis" : nivel(z.load).culoare),
          intensitate: intensitate(z.load ?? 0),
          ales: z.zone_id === ales,
        },
      );
  }, [harta, ocupare, ales]);

  useEffect(() => {
    if (!harta) return;
    harta.setFilter("puncte", categorie && categorie !== "toate" ? ["==", ["get", "categorie"], categorie] : null);
    // Toate la un loc s-ar călca unele pe altele: cele care nu încap apar pe măsură ce mărești harta.
    // O singură categorie aleasă se vede toată, chiar dacă pictogramele se suprapun.
    harta.setLayoutProperty("puncte", "icon-allow-overlap", categorie !== "toate");
    harta.setLayoutProperty("puncte", "visibility", categorie && !drum ? "visible" : "none");
  }, [harta, categorie, drum]);

  useEffect(() => {
    if (!harta) return;
    for (const strat of STRATURI_DRUM) harta.setLayoutProperty(strat, "visibility", drum ? "visible" : "none");
    for (const strat of STRATURI_DOAR_INCINTA) harta.setLayoutProperty(strat, "visibility", drum ? "none" : "visible");
    // La pornire harta este deja pe incintă; se mișcă doar când se schimbă vederea.
    if (drum) incadreazaDrum(harta, 600);
    else if (fostDrum.current) incadreaza(harta, 600);
    fostDrum.current = drum;
  }, [harta, drum]);
  useEffect(() => {
    harta?.getSource<GeoJSONSource>("inele")?.setData(benziInele(inele?.rings ?? []));
  }, [harta, inele]);

  // Fiecare punct alunecă de unde se vede acum spre noua lui poziție.
  useEffect(() => {
    const acum = performance.now();
    const noi = new Map<string, Alunecare>();
    for (const p of puncte) {
      const la: Punct = [p.lon, p.lat];
      const vechi = miscare.current.get(p.dot_id);
      const neschimbat = vechi && vechi.la[0] === la[0] && vechi.la[1] === la[1];
      noi.set(p.dot_id, {
        de: vechi ? unde(vechi, acum) : la,
        la,
        inceput: neschimbat ? vechi.inceput : acum,
        ...(neschimbat && { de: vechi.de }),
        bilet: p.audience === "ticket",
        marioneta: p.puppet_device_id,
      });
    }
    miscare.current = noi;
  }, [puncte]);

  useEffect(() => {
    const inceput = performance.now();
    // Un anunț rămâne în listă câteva secunde, dar zona se luminează o singură dată.
    const noi = [
      ...sosiri.map((s) => ({ ...s, fel: s.cati || s.telefoane.length > 0 ? ("multi" as const) : ("cativa" as const) })),
      ...plecari.map((p) => ({ ...p, fel: "plecare" as const })),
    ].filter((p) => p.id > ultimulPuls.current);
    ultimulPuls.current = Math.max(ultimulPuls.current, ...noi.map((p) => p.id));
    pulsuri.current.push(...noi.map(({ zona, fel }) => ({ zona, fel, inceput })));
  }, [sosiri, plecari]);

  useEffect(() => {
    if (!harta) return;
    const putinaMiscare = window.matchMedia("(prefers-reduced-motion: reduce)");
    // Culorile se citesc o dată, nu la fiecare cadru.
    const culori = new Map<string, string>();
    const cul = (nume: string) => culori.get(nume) ?? culori.set(nume, culoare(nume)).get(nume)!;
    const scris = getComputedStyle(document.body).fontFamily;
    // Un punct desenat o dată, cu marginea lui, apoi copiat pentru fiecare om: mult mai ieftin decât câte un cerc.
    const pete = new Map<string, Pata>();
    const pata = (raza: number, dpr: number): Pata => {
      const cheie = `${raza}|${dpr}`;
      let p = pete.get(cheie);
      if (!p) {
        const margine = raza + 1.5;
        const una = (nume: string) => {
          const panza = Object.assign(document.createElement("canvas"), { width: Math.ceil(2 * margine * dpr), height: Math.ceil(2 * margine * dpr) });
          const c = panza.getContext("2d")!;
          c.scale(dpr, dpr);
          for (const [culoarea, r] of [[cul("background"), raza + 1], [cul(nume), raza]] as const) {
            c.fillStyle = culoarea;
            c.beginPath();
            c.arc(margine, margine, r, 0, 2 * Math.PI);
            c.fill();
          }
          return panza;
        };
        p = { bilet: una("bilet"), promenada: una("promenada"), margine };
        pete.set(cheie, p);
      }
      return p;
    };
    const latimi = new Map<string, number>();
    /** Locurile ocupate de cifrele zonelor: numele punctelor de interes nu se scriu peste ele. */
    let cutii: { x: number; y: number; w: number; h: number }[] = [];
    const marimi = new Map<HTMLElement, { w: number; h: number }>();
    let ultimii: unknown = null;
    let cadru = 0;
    const pas = () => {
      cadru = requestAnimationFrame(pas);
      const acum = performance.now();
      const panza = canvas.current;
      const c = panza?.getContext("2d");
      const { sim: s, selectie: aleasa, toti: cuToti, categorie: categoria } = deDesenat.current;
      const { oameni: totiOamenii, loc: locOameni } = oameniAcum();
      const o = cuToti && locOameni ? totiOamenii : null;
      const tOameni = o && !putinaMiscare.matches && o.durata > 0 ? Math.min(1, (acum - o.inceput) / o.durata) : 1;
      let aluneca = false;
      for (const p of miscare.current.values())
        if (acum - p.inceput < ALUNECARE_MS) {
          aluneca = true;
          break;
        }
      const telefoaneVii = aluneca || trase.current.size > 0 || asteptare.current.size > 0;
      const pulseaza = !!s?.stare.challenges?.some((p) => !["resolved", "failed"].includes(p.state));
      // Fără nimic în mișcare, harta nu se redesenează: privită doar, nu consumă nimic.
      const viu = pulsuri.current.length > 0 || telefoaneVii || tOameni < 1 || o !== ultimii || pulseaza;
      const mutat = murdar.current;
      if (!viu && !mutat) return;
      murdar.current = false;
      ultimii = o;
      const { clientWidth: latime, clientHeight: inaltime } = harta.getContainer();

      // Etichetele se așază doar când harta s-a mișcat sau pagina s-a redesenat. Întâi toate citirile, apoi toate
      // scrierile, ca browserul să nu recalculeze pagina pentru fiecare etichetă.
      if (mutat) {
        marimi.clear();
        for (const el of [
          ...etichetePorti.current.values(), ...etichete.current.values(), ...butoane.current.values(), ...insigne.current.values(),
          ...eticheteInele.current.values(), ...eticheteApropiere.current.values(),
        ])
          marimi.set(el, { w: el.offsetWidth, h: el.offsetHeight });
        const cutiiPorti: { x: number; y: number; w: number; h: number }[] = [];
        const etichetaSub = new Map<string, boolean>();
        for (const g of PORTI) {
          const el = etichetePorti.current.get(g.id);
          if (!el) continue;
          const { w: lat, h: inalt } = marimi.get(el)!;
          const { x, y } = harta.project(g.pct);
          const stanga = Math.min(Math.max(x - lat / 2, 4), latime - lat - 4);
          // Porțile sunt pe margine: eticheta stă dedesubt sau, la marginea de jos, deasupra.
          const sub = y + 12 + inalt < inaltime;
          const ascunsa = x < -20 || x > latime + 20 || y < -20 || y > inaltime + 20;
          etichetaSub.set(g.id, sub);
          if (!ascunsa) cutiiPorti.push({ x: stanga, y: sub ? y + 10 : y - 10 - inalt, w: lat, h: inalt });
          el.style.transform = `translate(${stanga}px, ${sub ? y + 10 : y - 10 - inalt}px)`;
          el.style.visibility = ascunsa ? "hidden" : "";
        }
        // Cifrele inelelor urcă de la intrare spre marginea de sus, la mijlocul fiecărei benzi.
        const cutiiInele: { x: number; y: number; w: number; h: number }[] = [];
        for (const [prag, el] of eticheteInele.current) {
          const { x, y } = harta.project(laDistanta(INTRARE, prag - LATIME_INEL / 2, harta.getBearing()));
          const { w: lat, h: inalt } = marimi.get(el)!;
          cutiiInele.push({ x: x - lat / 2, y: y - inalt / 2, w: lat, h: inalt });
          el.style.transform = `translate(${x}px, ${y}px) translate(-50%, -50%)`;
        }
        // Numele intrării lângă zonele ei, în afara lor, departe de incintă; peste cifrele inelelor nu se scrie: rămâne
        // în „Spre intrări”.
        const centru = harta.project(INTRARE);
        for (const [poarta, el] of eticheteApropiere.current) {
          const colturi = GRUPE_APROPIERE.get(poarta)!.map((p) => harta.project(p));
          const { w: lat, h: inalt } = marimi.get(el)!;
          const libera = (loc: { x: number; y: number }, a: keyof typeof MUTARE_ETICHETA) => {
            const b = cutieEticheta(loc, a, lat, inalt);
            return !cutiiInele.some((c) => b.x < c.x + c.w && c.x < b.x + b.w && b.y < c.y + c.h && c.y < b.y + b.h);
          };
          // Pe un ecran îngust, zonele stau sub cifre: se încearcă celelalte laturi ale punctului, apoi un punct mai
          // depărtat pe aceeași direcție.
          let ales: { x: number; y: number; aliniere: keyof typeof MUTARE_ETICHETA } | null = null;
          for (let mai = 0; mai <= 96 && !ales; mai += 12) {
            const loc = locEticheta(centru, colturi, 6 + mai);
            const a = alinieriDeIncercat(loc.aliniere).find((x) => libera(loc, x));
            if (a) ales = { ...loc, aliniere: a };
          }
          const pus = ales ?? locEticheta(centru, colturi);
          el.style.transform = `translate(${pus.x}px, ${pus.y}px) ${MUTARE_ETICHETA[pus.aliniere]}`;
          el.style.visibility = ales ? "" : "hidden";
        }
        cutii = [];
        for (const [id, el] of etichete.current) {
          const { x, y } = harta.project(CENTRE.get(id)!);
          const { w: lat, h: inalt } = marimi.get(el)!;
          cutii.push({ x: x - lat / 2 - 4, y: y - inalt / 2 - 4, w: lat + 8, h: inalt + 8 });
          el.style.transform = `translate(${x}px, ${y}px) translate(-50%, -50%)`;
        }
        // Insigna agentului stă lângă cercul porții, după regula din `pozitieInsigna`; fără loc liber în cadru, nu se
        // desenează (propoziția ei rămâne pentru cititorul de ecran).
        for (const g of PORTI) {
          const el = insigne.current.get(g.id);
          if (!el) continue;
          const { w: lat, h: inalt } = marimi.get(el)!;
          const { x, y } = harta.project(g.pct);
          const p = pozitieInsigna({ x, y }, { lat, inalt }, etichetaSub.get(g.id) ?? true, { latime, inaltime }, [...cutii, ...cutiiPorti]);
          const inafara = x < -20 || x > latime + 20 || y < -20 || y > inaltime + 20;
          if (p) el.style.transform = `translate(${p.x}px, ${p.y}px)`;
          const ascunsa = String(!p || inafara);
          if (el.dataset.ascunsa !== ascunsa) el.dataset.ascunsa = ascunsa;
        }
      }

      if (panza && c) {
        const [w, h] = [latime, inaltime];
        // Peste 2, pânza ar avea de patru ori mai mulți pixeli fără ca punctele să se vadă mai bine.
        const dpr = Math.min(window.devicePixelRatio || 1, 2);
        if (panza.width !== Math.round(w * dpr) || panza.height !== Math.round(h * dpr)) {
          panza.width = Math.round(w * dpr);
          panza.height = Math.round(h * dpr);
        }
        c.setTransform(dpr, 0, 0, dpr, 0, 0);
        c.clearRect(0, 0, w, h);

        pulsuri.current = pulsuri.current.filter((p) => acum - p.inceput < PULS_MS);
        for (const p of pulsuri.current) {
          const t = putinaMiscare.matches ? 0.4 : (acum - p.inceput) / PULS_MS;
          c.beginPath();
          for (const colt of CONTUR.get(p.zona) ?? []) {
            const { x, y } = harta.project(colt);
            c.lineTo(x, y);
          }
          c.closePath();
          c.globalAlpha = (1 - t) * TARIE[p.fel];
          // O plecare doar se stinge, fără strălucire.
          c.strokeStyle = c.shadowColor = cul(p.fel === "plecare" ? "muted-foreground" : "foreground");
          c.shadowBlur = p.fel === "plecare" ? 0 : 24 * (1 - t);
          c.lineWidth = p.fel === "multi" ? 4 : 2.5;
          c.stroke();
        }
        c.globalAlpha = 1;
        c.shadowBlur = 0;

        const linie = (id: string, nume: string, grosime: number, intrerupta: boolean) => {
          const colturi = ALEI.get(id)?.map((p) => harta.project(p));
          if (!colturi) return;
          c.beginPath();
          for (const { x, y } of colturi) c.lineTo(x, y);
          c.setLineDash(intrerupta ? [7, 6] : []);
          c.strokeStyle = cul(nume);
          c.lineWidth = grosime;
          c.stroke();
          c.setLineDash([]);
        };
        if (aleasa?.fel === "alee") linie(aleasa.id, "foreground", 3, false);
        for (const a of s?.stare.paths ?? []) if (a.closed) linie(a.id, "plin", 4, true);

        // Punctele cresc puțin când mărești harta; de departe rămân mici, ca mulțimea să se vadă ca mulțime.
        const peste = harta.getZoom() - zoomCadru.current;
        const baza = o ? (w < 600 ? 1.25 : 1.75) : Math.min(2.5, 1.2 + w / 1000);
        const raza = Math.round(4 * Math.min(4.5, Math.max(1, baza + 0.9 * peste))) / 4;
        const { bilet, promenada, margine } = pata(raza, dpr);
        let desenate = 0;
        if (o && locOameni) {
          // La scara complexului, drumul de la metri la pixeli e o transformare afină: trei puncte o dau pe toată.
          const a = harta.project(locOameni.spreGrade([0, 0]));
          const b = harta.project(locOameni.spreGrade([100, 0]));
          const d = harta.project(locOameni.spreGrade([0, 100]));
          const [ax, ay, bx, by] = [(b.x - a.x) / 100, (b.y - a.y) / 100, (d.x - a.x) / 100, (d.y - a.y) / 100];
          const { de, la, n } = o;
          for (let i = 0; i < n; i++) {
            const mx = de[2 * i] + (la[2 * i] - de[2 * i]) * tOameni;
            const my = de[2 * i + 1] + (la[2 * i + 1] - de[2 * i + 1]) * tOameni;
            const x = a.x + ax * mx + bx * my;
            const y = a.y + ay * mx + by * my;
            if (x < -margine || y < -margine || x > w + margine || y > h + margine) continue;
            c.drawImage(o.bilet[i] ? bilet : promenada, x - margine, y - margine, 2 * margine, 2 * margine);
          }
          desenate = n;
        } else {
          for (const p of miscare.current.values()) {
            if (p.marioneta) continue;
            const { x, y } = harta.project(putinaMiscare.matches ? p.la : unde(p, acum));
            c.drawImage(p.bilet ? bilet : promenada, x - margine, y - margine, 2 * margine, 2 * margine);
            desenate++;
          }
        }
        // Câte puncte sunt desenate, pentru testele care compară paginile între ele.
        if (panza.dataset.puncte !== String(desenate)) panza.dataset.puncte = String(desenate);

        // De aproape, fiecare punct de interes își primește numele, lângă pictogramă. Apar treptat, nu dintr-odată.
        const tarie = Math.min(1, (peste - ZOOM_NUME) / 0.4);
        if (tarie > 0 && categoria && !peDrum.current.drum) {
          c.font = `500 11px ${scris}`;
          c.textBaseline = "middle";
          c.lineJoin = "round";
          c.lineWidth = 3;
          c.globalAlpha = tarie;
          c.strokeStyle = cul("background");
          c.fillStyle = cul("foreground");
          const ocupate = cutii.slice();
          for (const p of PUNCTE_INTERES) {
            if (categoria !== "toate" && p.categorie !== categoria) continue;
            const { x, y } = harta.project(p.pct);
            if (x < -20 || y < -10 || x > w || y > h + 10) continue;
            const nume = NUME_PUNCT.get(p.id)!;
            const lat = latimi.get(nume) ?? latimi.set(nume, c.measureText(nume).width).get(nume)!;
            const cutie = { x: x + 12, y: y - 8, w: lat + 6, h: 16 };
            if (ocupate.some((q) => cutie.x < q.x + q.w && cutie.x + cutie.w > q.x && cutie.y < q.y + q.h && cutie.y + cutie.h > q.y)) continue;
            ocupate.push(cutie);
            c.strokeText(nume, x + 14, y);
            c.fillText(nume, x + 14, y);
          }
          c.globalAlpha = 1;
        }
      }

      if (c && s) {
        const { stare, personal, loc } = s;
        // Angajații: pătrate, ca să nu se confunde cu vizitatorii, în culoarea lor din temă (`--ff-staff`).
        for (const [, mx, my] of personal) {
          const { x, y } = harta.project(loc.spreGrade([mx, my]));
          c.fillStyle = cul("background");
          c.fillRect(x - 5.5, y - 5.5, 11, 11);
          c.fillStyle = cul("angajat");
          c.fillRect(x - 4, y - 4, 8, 8);
        }
        const inel = (mx: number, my: number, nume: string, puls: boolean) => {
          const { x, y } = harta.project(loc.spreGrade([mx, my]));
          const t = puls && !putinaMiscare.matches ? (acum % 1200) / 1200 : 0.2;
          c.strokeStyle = cul(nume);
          c.lineWidth = 3;
          c.beginPath();
          c.arc(x, y, 12, 0, 2 * Math.PI);
          c.stroke();
          c.globalAlpha = 1 - t;
          c.beginPath();
          c.arc(x, y, 12 + 18 * t, 0, 2 * Math.PI);
          c.stroke();
          c.globalAlpha = 1;
        };
        for (const n of stare.staffing?.needs ?? []) if (n.shortfall > 0) inel(n.x, n.y, "aproape-plin", false);
        for (const p of stare.challenges ?? [])
          if (!["resolved", "failed"].includes(p.state)) inel(p.x, p.y, p.state === "open" ? "plin" : "aproape-plin", true);
      }

      // Telefoanele echipei se mută doar când harta sau ele s-au mișcat.
      if (!mutat && !telefoaneVii) return;
      const { drum: peDrumAcum, telefoane } = peDrum.current;
      const inIncinta = new Map<string, Alunecare>();
      for (const p of miscare.current.values()) if (p.marioneta) inIncinta.set(p.marioneta, p);
      const ocupate: { x: number; y: number }[] = [];
      lista.current.forEach((m, i) => {
        const el = butoane.current.get(m.device_id);
        if (!el) return;
        const punct = inIncinta.get(m.device_id);
        const tinta = asteptare.current.get(m.device_id);
        if (tinta && punct && aproape(punct.la, tinta.pct)) {
          // A ajuns: rămâne unde a fost lăsat, nu mai alunecă din locul vechi.
          punct.de = punct.la;
          asteptare.current.delete(m.device_id);
        } else if (tinta && acum > tinta.pana) asteptare.current.delete(m.device_id);
        // Pe drum, telefonul stă la mijlocul inelului lui, în direcția în care a fost lăsat.
        const inel = peDrumAcum ? telefoane.get(m.device_id) : undefined;
        if (inel && tinta?.inel === inel.distance_m) asteptare.current.delete(m.device_id);
        const peInel =
          inel &&
          laDistanta(
            INTRARE,
            inel.distance_m - LATIME_INEL / 2,
            directii.current.get(m.device_id) ?? harta.getBearing() + 180 + EVANTAI[i % EVANTAI.length],
          );
        const pct = asteptare.current.get(m.device_id)?.pct ?? peInel ?? (punct ? unde(punct, acum) : coordonate(m));
        // Un telefon care nu a fost încă așezat nicăieri așteaptă în colțul hărții.
        const tragere = trase.current.get(m.device_id);
        const loc = tragere?.pornita
          ? { x: tragere.x, y: tragere.y }
          : pct ? harta.project(pct) : { x: 72, y: inaltime - 28 - SUB_PUNCT - i * 48 };
        if (!tragere?.pornita) {
          // Un telefon din afara hărții așteaptă la margine, ca să poată fi tras înapoi.
          const margine = (marimi.get(el)?.w ?? el.offsetWidth) / 2 + 4;
          loc.x = Math.min(Math.max(loc.x, margine), latime - margine);
          loc.y = Math.min(Math.max(loc.y, 10), inaltime - SUB_PUNCT - 26);
          // Două telefoane în același loc stau unul sub altul.
          while (ocupate.some((q) => Math.abs(q.x - loc.x) < 80 && Math.abs(q.y - loc.y) < 40) && loc.y < inaltime - SUB_PUNCT - 26) loc.y += 46;
          ocupate.push(loc);
        }
        const asezat = `translate(${loc.x}px, ${loc.y + SUB_PUNCT}px) translate(-50%, -50%)`;
        if (el.style.transform !== asezat) el.style.transform = asezat;
        if (el.style.visibility) el.style.visibility = "";
        const ajunge = String(asteptare.current.has(m.device_id));
        if (el.dataset.ajunge !== ajunge) el.dataset.ajunge = ajunge;
      });
    };
    cadru = requestAnimationFrame(pas);
    return () => cancelAnimationFrame(cadru);
  }, [harta]);

  const zonaDeSub = (x: number, y: number) => {
    const id = harta?.queryRenderedFeatures([x, y], { layers: ["zone"] })[0]?.id;
    return id === undefined ? null : String(id);
  };
  useEffect(() => {
    laClic.current = (x, y, pct) => {
      // La 5 km, incinta e prea mică pentru a alege ceva din ea.
      if (drum) return;
      const poarta = PORTI.find((g) => {
        const p = harta!.project(g.pct);
        return !g.personal && Math.hypot(p.x - x, p.y - y) < LANGA_POARTA;
      });
      const zona = zonaDeSub(x, y);
      const deInteres = alegere ? undefined : harta!.queryRenderedFeatures([x, y], { layers: ["puncte"] })[0]?.properties.id;
      setPunct(PUNCTE_INTERES.find((p) => p.id === deInteres) ?? null);
      if (deInteres) return;
      if (alegere) {
        if (sim) alegere.gata({ gate: poarta?.id, zone: zona ?? undefined, at: sim.loc.spreMetri(pct) }, pct);
        return;
      }
      if (poarta) return onSelectie({ fel: "poarta", id: poarta.id });
      if (zona) return onSelectie({ fel: "zona", id: zona });
      const alee = harta!.queryRenderedFeatures([[x - 4, y - 4], [x + 4, y + 4]], { layers: ["alei"] })[0]?.properties.id;
      onSelectie(alee && sim ? { fel: "alee", id: alee } : null);
    };
  });
  const locul = (e: React.PointerEvent) => {
    const cadru = container.current!.getBoundingClientRect();
    return { x: e.clientX - cadru.left, y: e.clientY - cadru.top };
  };

  const detalii = ocupare?.zones.find((z) => z.zone_id === ales);
  const deLaAgent = (fel: Selectie["fel"], id: string) => agent?.find((a) => a.selectie.fel === fel && a.selectie.id === id)?.n;
  // Porțile au insigna lângă cercul lor, zonele în eticheta lor; o alee nu are unde s-o poarte.
  const portiAgent = PORTI.flatMap((g) => {
    const n = deLaAgent("poarta", g.id);
    return n === undefined ? [] : [{ g, n }];
  });
  const insigneAgent = portiAgent.length + (ocupare?.zones.filter((z) => deLaAgent("zona", z.zone_id) !== undefined).length ?? 0);
  return (
    <>
    <div
      // Doar cu secțiunea „Agent” pornită: un loc cu nume unde focusul poate fi adus din afară (după ce se închide o
      // evidențiere), fără ca harta să intre în ordinea tastei Tab și fără inel. Fără ea, containerul rămâne cum era.
      {...(agent !== undefined && { "data-harta": "", role: "region", "aria-label": "Hartă", tabIndex: -1 })}
      className={cn("@container relative aspect-[5/4] max-h-[calc(100svh-13rem)] min-h-96 w-full overflow-clip caroiaj rounded-lg bg-background ring-1 ring-foreground/8", agent !== undefined && "outline-none", alegere && "cursor-crosshair ring-2 ring-primary [&_canvas]:cursor-crosshair")}
    >
      {/* MapLibre pune pe container propria poziționare, deci dimensiunea vine din părinte. */}
      <div className="absolute inset-0">
        <div ref={container} className="size-full" />
      </div>
      <canvas ref={canvas} aria-hidden className={cn("pointer-events-none absolute inset-0 size-full", drum && "invisible")} />

      <ul aria-label="Intrări" className={cn("pointer-events-none absolute inset-0", (!harta || drum) && "invisible")}>
        {PORTI.map((g) => {
          const senzor = senzori.find((s) => s.gate_id === g.id);
          const poarta = sim?.stare.gates.find((x) => x.id === g.id);
          const inchisa = poarta?.open === false;
          const viu = senzor?.status === "ok";
          const inauntru = Math.max(0, (senzor?.total_in ?? 0) - (senzor?.total_out ?? 0));
          const cifra = g.personal ? (senzor?.total_in === undefined ? senzor?.total : inauntru) : senzor?.total_in;
          const Icon = inchisa ? DoorClosed : g.personal ? Radio : DoorOpen;
          return (
            <li key={g.id} ref={(el) => {
              if (el) etichetePorti.current.set(g.id, el);
              else etichetePorti.current.delete(g.id);
            }} className="absolute top-0 left-0">
              <button
                type="button"
                aria-pressed={selectie?.fel === "poarta" && selectie.id === g.id}
                onClick={() => {
                  // Intrarea personalului nu există în simulare, deci nu poate fi aleasă ca loc.
                  if (!alegere) onSelectie({ fel: "poarta", id: g.id });
                  else if (!g.personal) alegere.gata({ gate: g.id }, g.pct);
                }}
                className={cn(
                  "pointer-events-auto flex items-center gap-1.5 rounded-full bg-card px-2 py-1 text-[11px] leading-tight whitespace-nowrap text-muted-foreground ring-1 ring-foreground/15 outline-none @lg:px-2.5 focus-visible:ring-2 focus-visible:ring-ring",
                  g.personal && "border border-foreground/60 text-foreground",
                  selectie?.fel === "poarta" && selectie.id === g.id && "ring-2 ring-foreground",
                )}
              >
                <Icon aria-hidden className={cn("size-3.5 shrink-0", inchisa && "text-plin", g.personal && viu && "text-lejer motion-safe:animate-pulse")} />
                <span className="sr-only @lg:not-sr-only">{g.nume}</span>
                <span className="font-mono font-medium tabular-nums text-foreground">
                  {/* Un senzor care tace nu a numărat zero treceri, iar ultima cifră ar fi veche. */}
                  {senzor?.status === "no_data" ? "fără semnal" : cifra === undefined ? "–" : <NumberFlow value={cifra} locales="ro-RO" />}
                </span>
                {poarta && poarta.queue > 0 && <span>coadă {poarta.queue}</span>}
                {inchisa && <span className="text-plin">închisă</span>}
              </button>
            </li>
          );
        })}
      </ul>

      {/* Cifrele stau sub telefoane: un telefon trebuie să poată fi apucat oriunde ar fi lăsat. */}
      <div className={cn("pointer-events-none absolute inset-0", (!harta || drum) && "invisible")}>
        {ocupare?.zones.map((z) => {
          const { hidden, people = 0 } = z.people.total;
          const n = z.load === undefined ? null : nivel(z.load);
          // Telefoanele noastre au prioritate față de sosirile anonime.
          const inchisa = sim?.stare.zones.find((x) => x.id === z.zone_id)?.closed;
          const aici = sosiri.filter((s) => s.zona === z.zone_id && s.text);
          const sosire = aici.find((s) => s.telefoane.length > 0) ?? aici[0];
          const nAgent = deLaAgent("zona", z.zone_id);
          return (
            <button
              key={z.zone_id}
              ref={(el) => {
                if (el) etichete.current.set(z.zone_id, el);
                else etichete.current.delete(z.zone_id);
              }}
              type="button"
              aria-pressed={z.zone_id === ales}
              aria-label={`${z.name}, oameni acum: ${hidden ? "sub 10" : people}${nAgent === undefined ? "" : `, ${textAgent(nAgent)}`}`}
              onClick={() =>
                alegere
                  ? alegere.gata({ zone: z.zone_id, at: sim?.loc.spreMetri(CENTRE.get(z.zone_id)!) }, CENTRE.get(z.zone_id)!)
                  : onSelectie(z.zone_id === ales ? null : { fel: "zona", id: z.zone_id })
              }
              className={cn(
                "pointer-events-auto absolute top-0 left-0 rounded-[10px] bg-background/80 px-1.5 py-1 text-center leading-tight whitespace-nowrap outline-none focus-visible:ring-2 focus-visible:ring-ring @lg:px-2.5",
                z.zone_id === ales && "bg-background/85 ring-1 ring-foreground",
              )}
            >
              <span className="hidden text-xs font-medium text-muted-foreground @lg:block">{z.name}</span>
              <span className="flex items-center justify-center gap-1.5 font-mono text-sm font-medium tabular-nums @lg:text-xl">
                {inchisa && <Lock role="img" aria-label="închisă" className="size-4 text-plin" />}
                {n && n.culoare !== "lejer" && <n.Icon aria-hidden className={cn("size-4", n.text)} />}
                {hidden ? "sub 10" : <NumberFlow value={people} locales="ro-RO" transformTiming={{ duration: 450, easing: "ease-out" }} />}
                {/* Pe rândul cifrei, după ea, ca eticheta să nu crească în înălțime. `aria-label` spune propoziția întreagă. */}
                {nAgent !== undefined && (
                  <span data-agent-chip={nAgent} aria-hidden className={INSIGNA}>
                    {scurtAgent(nAgent)}
                  </span>
                )}
              </span>
              {sosire && (
                // Animație CSS, nu `motion`: pornește o dată și nu o ia de la capăt la fiecare mesaj nou.
                <span
                  key={sosire.id}
                  aria-hidden
                  style={{ animationDuration: `${sosire.telefoane.length > 0 ? ANUNT_MS : 1800}ms` }}
                  className="animate-sosire pointer-events-none absolute bottom-full left-1/2 rounded-full bg-foreground px-2 py-0.5 text-xs font-semibold text-background @lg:text-sm"
                >
                  {sosire.telefoane.length > 0 ? `${sosire.telefoane.join(", ")} a intrat` : sosire.cati ? `+${sosire.cati}` : "a venit cineva"}
                </span>
              )}
            </button>
          );
        })}
      </div>

      {/* Angajații trimiși de agent la porți: insigne lângă cercul fiecărei porți, deasupra etichetelor, fără clic. */}
      {portiAgent.length > 0 && (
        <ul aria-label="Angajați trimiși de agent la porți" className={cn("pointer-events-none absolute inset-0", (!harta || drum) && "invisible")}>
          {portiAgent.map(({ g, n }) => (
            <li
              key={g.id}
              ref={(el) => {
                if (el) insigne.current.set(g.id, el);
                else insigne.current.delete(g.id);
              }}
              data-agent-insigna={n}
              className="group absolute top-0 left-0 flex"
            >
              {/* Când nu are loc liber, se ascunde doar desenul; propoziția rămâne pentru cititorul de ecran. */}
              <span aria-hidden className={cn(INSIGNA, "group-data-[ascunsa=true]:invisible")}>
                {scurtAgent(n)}
              </span>
              <span className="sr-only">{textAgentLa(n, g.nume)}</span>
            </li>
          ))}
        </ul>
      )}

      {drum && harta && (
        <ul aria-label="Oameni pe drum spre intrare, pe inele de distanță" className="pointer-events-none absolute inset-0">
          {PRAGURI.map((prag) => {
            const inel = inele?.rings.find((r) => r.distance_m === prag);
            return (
              <li
                key={prag}
                ref={(el) => {
                  if (el) eticheteInele.current.set(prag, el);
                  else eticheteInele.current.delete(prag);
                }}
                className="absolute top-0 left-0 rounded-md bg-background/65 px-1.5 py-0.5 text-center text-[11px] leading-[1.2] whitespace-nowrap text-muted-foreground backdrop-blur-[3px] @2xl:px-2 @2xl:py-1 @2xl:text-xs"
              >
                <span className="block">
                  <span className="font-medium text-foreground">{km(prag)}</span>
                  {inel && (
                    <>
                      {" · "}
                      <strong className="font-mono font-medium tabular-nums text-foreground">{cifra(inel.on_the_way)}</strong> pe drum
                    </>
                  )}
                </span>
                {inel && (
                  <span className="block">
                    sosesc în 15 min: <span className="font-mono tabular-nums text-foreground">{cifra(inel.arriving_15m)}</span>
                  </span>
                )}
              </li>
            );
          })}
        </ul>
      )}

      {drum && harta && GRUPE_APROPIERE.size > 0 && (
        <ul aria-label="Zone de apropiere" className="pointer-events-none absolute inset-0">
          {[...GRUPE_APROPIERE.keys()].map((poarta) => (
            <li
              key={poarta}
              ref={(el) => {
                if (el) eticheteApropiere.current.set(poarta, el);
                else eticheteApropiere.current.delete(poarta);
              }}
              className="absolute top-0 left-0 rounded-md bg-background/80 px-1.5 py-0.5 text-[11px] leading-[1.2] font-medium whitespace-nowrap text-bilet"
            >
              <span className="sr-only">Spre </span>
              {numeIntrare(poarta)}
            </li>
          ))}
        </ul>
      )}

      <div className={cn("pointer-events-none absolute inset-0", !harta && "invisible")}>
        {marionete.map((m) => {
          const inel = drum ? inele?.puppets.find((p) => p.device_id === m.device_id) : undefined;
          const nume = `${m.label ?? "Telefon demo"}${
            inel ? ` · la ${km(inel.distance_m)}${inel.eta_seconds ? `, ajunge în ${Math.max(1, Math.round(inel.eta_seconds / 60))} min` : ""}` : ""
          }`;
          return (
          <button
            key={m.device_id}
            ref={(el) => {
              if (el) butoane.current.set(m.device_id, el);
              else butoane.current.delete(m.device_id);
            }}
            type="button"
            style={{ visibility: "hidden" }}
            title={onMuta ? (drum ? "Trage-mă pe un inel" : "Trage-mă pe hartă") : "Telefon al echipei. Se mută din Urmărire."}
            aria-label={onMuta ? `${nume}: trage pe ${drum ? "un inel" : "hartă"} sau folosește lista „Mută în”` : nume}
            onPointerDown={(e) => {
              if (!onMuta || e.button !== 0 || trase.current.has(m.device_id)) return;
              e.currentTarget.setPointerCapture(e.pointerId);
              // Punctul rămâne la aceeași distanță de deget, ca eticheta să nu sară când e apucată.
              const eticheta = e.currentTarget.getBoundingClientRect();
              const dx = eticheta.left + eticheta.width / 2 - e.clientX;
              const dy = eticheta.top + eticheta.height / 2 - SUB_PUNCT - e.clientY;
              const { x, y } = locul(e);
              trase.current.set(m.device_id, {
                x: x + dx, y: y + dy, dx, dy, deX: e.clientX, deY: e.clientY, pointer: e.pointerId, pornita: false,
              });
            }}
            onPointerMove={(e) => {
              const t = trase.current.get(m.device_id);
              if (t?.pointer !== e.pointerId) return;
              if (!t.pornita && Math.hypot(e.clientX - t.deX, e.clientY - t.deY) < PRAG_TRAGERE) return;
              const { x, y } = locul(e);
              trase.current.set(m.device_id, { ...t, x: x + t.dx, y: y + t.dy, pornita: true });
              if (drum) return;
              const zona = zonaDeSub(x + t.dx, y + t.dy);
              if (zona !== ales) onAlege?.(zona);
            }}
            onPointerUp={async (e) => {
              const t = trase.current.get(m.device_id);
              if (t?.pointer !== e.pointerId) return;
              trase.current.delete(m.device_id);
              if (!t.pornita || !harta || !onMuta) return;
              onAlege?.(null);
              let pct = harta.unproject([t.x, t.y]).toArray() as Punct;
              let inel: number | undefined;
              if (drum) {
                // Lăsat pe un inel, telefonul merge la mijlocul benzii, în direcția aleasă: sigur dincoace de prag.
                const { metri, grade } = spre(INTRARE, pct);
                inel = (metri > RAZA_INCINTA && pragul(metri)) || undefined;
                if (inel) {
                  pct = laDistanta(INTRARE, inel - LATIME_INEL / 2, grade);
                  directii.current.set(m.device_id, grade);
                } else directii.current.delete(m.device_id);
              }
              asteptare.current.set(m.device_id, { pct, pana: performance.now() + ASTEPTARE_MS, dupa: m.sequence, inel });
              if (!(await onMuta(m, pct))) asteptare.current.delete(m.device_id);
            }}
            onPointerCancel={(e) => {
              if (trase.current.get(m.device_id)?.pointer !== e.pointerId) return;
              trase.current.delete(m.device_id);
              onAlege?.(null);
            }}
            className={cn(
              "group pointer-events-auto absolute top-0 left-0 flex min-h-11 items-center gap-1.5 rounded-full bg-foreground px-3 text-sm font-semibold whitespace-nowrap text-background shadow-lg outline-none select-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background",
              onMuta ? "cursor-grab touch-none active:cursor-grabbing" : "cursor-default",
            )}
          >
            <span aria-hidden className="absolute bottom-full left-1/2 h-[26px] w-0.5 -translate-x-1/2 bg-foreground">
              <i className="absolute -top-1.5 left-1/2 size-3 -translate-x-1/2 rounded-full bg-foreground ring-2 ring-background" />
            </span>
            <span className="absolute inset-0 rounded-full ring-2 ring-foreground group-data-[ajunge=true]:motion-safe:animate-ping" aria-hidden />
            <Smartphone aria-hidden className="size-4" /> {nume}
          </button>
          );
        })}
      </div>

      {INELE_DRUM && !alegere && (
        <div role="group" aria-label="Ce arată harta" className="absolute top-3 right-3 flex gap-0.5 rounded-lg bg-card/88 p-0.5 shadow-lg ring-1 ring-foreground/15 backdrop-blur-[18px]">
          {VEDERI.map((v) => (
            <Button
              key={v.id}
              variant={vedere === v.id ? "default" : "ghost"}
              className="h-10 px-3 text-xs lg:h-7.5"
              aria-pressed={vedere === v.id}
              disabled={!harta}
              onClick={() => setVedere(v.id)}
            >
              {v.nume}
            </Button>
          ))}
        </div>
      )}
      {drum && stareInele.fel !== "ok" && (
        <p role="status" className="pointer-events-none absolute top-3 left-3 max-w-[calc(100%-11rem)] rounded-md bg-background/85 px-2 py-1 text-xs text-muted-foreground">
          {stareInele.fel === "lipsa"
            ? "Serverul nu dă încă inelele: se văd doar distanțele."
            : stareInele.fel === "eroare"
              ? "Inelele nu au putut fi citite. Se încearcă din nou."
              : "Se citesc inelele…"}
        </p>
      )}

      {alegere && (
        <p role="status" className="pointer-events-none absolute top-3 left-1/2 -translate-x-1/2 rounded-full bg-primary px-4 py-2 text-sm font-semibold whitespace-nowrap text-primary-foreground shadow-lg">
          Apasă pe hartă: {alegere.ce}
        </p>
      )}
      {detalii && harta && !drum && (
        <dl
          aria-hidden
          className="pointer-events-none absolute bottom-4 left-4 hidden w-70 grid-cols-[auto_1fr] gap-x-3 gap-y-1.5 rounded-lg bg-card/88 p-3.5 text-xs shadow-[0_12px_32px] shadow-background/32 ring-1 ring-foreground/15 backdrop-blur-[18px] sm:grid [&_dd]:text-right [&_dd]:font-mono [&_dt]:text-muted-foreground"
        >
          <div className="col-span-full mb-0.5 flex items-center justify-between gap-2">
            <strong className="font-heading text-sm font-semibold">{detalii.name}</strong>
            <span className="flex items-center gap-1.5 text-muted-foreground">
              <i className={cn("size-1.5 rounded-full", detalii.requires_ticket ? "bg-bilet" : "bg-promenada")} />
              {detalii.requires_ticket ? "cu bilet" : "acces liber"}
            </span>
          </div>
          <dt>Oameni acum</dt>
          <dd>
            {detalii.people.total.hidden ? "sub 10" : detalii.people.total.people?.toLocaleString("ro-RO")}
            {detalii.capacity !== undefined && ` din ${detalii.capacity.toLocaleString("ro-RO")}`}
          </dd>
        </dl>
      )}
      {punct && !drum && (
        <p role="status" className="pointer-events-none absolute top-3 left-3 max-w-[calc(100%-11rem)] rounded-md bg-background/85 px-2 py-1 text-xs text-muted-foreground">
          <strong className="font-medium text-foreground">{punct.nume}</strong>,{" "}
          {CATEGORII.find((c) => c.id === punct.categorie)?.nume.toLowerCase()}, {ZONE.find((z) => z.id === punct.zona)?.nume}
        </p>
      )}
      {eroare && (
        <p className="absolute inset-0 flex items-center justify-center p-6 text-center text-sm text-muted-foreground">
          Harta nu a pornit în acest browser.{onMuta && " Telefoanele se pot muta din lista alăturată."}
        </p>
      )}
      <div className="absolute right-3 bottom-3 flex flex-col gap-1">
        {[
          { nume: "Mărește harta", Icon: Plus, laClick: () => harta?.zoomIn() },
          { nume: "Micșorează harta", Icon: Minus, laClick: () => harta?.zoomOut() },
          { nume: "Arată toată harta", Icon: Maximize, laClick: () => harta && (drum ? incadreazaDrum : incadreaza)(harta, 400) },
        ].map((b) => (
          <Button key={b.nume} variant="secondary" size="icon-lg" className="size-11 lg:size-8.5" aria-label={b.nume} disabled={!harta} onClick={b.laClick}>
            <b.Icon />
          </Button>
        ))}
      </div>
    </div>
    {drum ? (
      <>
      <p className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted-foreground">
        <span className="flex items-center gap-1.5">
          inel gol
          <i className="h-1.5 w-14 rounded-full bg-linear-to-r from-bilet/10 to-bilet/60" />
          mai mulți pe drum
        </span>
        <span>Doar vizitatorii cu bilet și cu aplicația, pe inele de 1 km în jurul intrării.</span>
        <span>Știm distanța, nu direcția.</span>
        {inele?.simulated && (
          <span className="flex items-center gap-1 text-foreground">
            <FlaskConical aria-hidden className="size-3.5" /> Date simulate
          </span>
        )}
      </p>
      {intrari && (
        <section aria-labelledby="spre-intrari-titlu" className="flex flex-col gap-1.5">
          <div className="flex flex-wrap items-baseline gap-x-2 px-1">
            <h3 id="spre-intrari-titlu" className="text-xs font-semibold">
              Spre intrări
            </h3>
            <p className="text-xs text-muted-foreground">vizitatori cu bilet în zonele de apropiere</p>
          </div>
          <ul className="grid grid-cols-[repeat(auto-fit,minmax(min(16rem,100%),1fr))] gap-2">
            {intrari.porti.map((p) => {
              const continut = (
                <>
                  <span className="min-w-0 truncate font-medium" title={p.nume}>
                    {p.nume}
                  </span>
                  <span className={cn("ml-auto whitespace-nowrap tabular-nums", p.fel === "valoare" ? "text-foreground" : "text-muted-foreground")}>
                    {p.text}
                  </span>
                </>
              );
              const rand = "flex min-h-11 w-full items-center gap-3 rounded-lg bg-card px-3 py-2 text-left text-sm ring-1 ring-foreground/8 lg:min-h-9";
              return (
                <li key={p.id} className="min-w-0">
                  {laPoarta ? (
                    <button
                      type="button"
                      onClick={() => laPoarta(p.id)}
                      aria-label={`${p.nume}: ${p.fel === "ascuns" ? "cifra oamenilor de pe drum este ascunsă" : p.text}. Vezi personalul porții în „Agent”.`}
                      className={cn(rand, "outline-none hover:bg-foreground/5 focus-visible:ring-2 focus-visible:ring-ring")}
                    >
                      {continut}
                      <ChevronRight aria-hidden className="size-4 shrink-0 text-angajat" />
                    </button>
                  ) : (
                    <div className={rand}>{continut}</div>
                  )}
                </li>
              );
            })}
          </ul>
          {intrari.toateAscunse && <p className="px-1 text-xs text-muted-foreground">{NOTA_ASCUNSE}</p>}
        </section>
      )}
      </>
    ) : (
    <>
    <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted-foreground">
      {suntOameni && (
        <span role="group" aria-label="Ce puncte arată harta" className="flex gap-0.5 rounded-lg bg-secondary p-0.5">
          {PUNCTE.map((f) => (
            <Button
              key={f.id}
              variant={felPuncte === f.id ? "default" : "ghost"}
              className="h-10 px-2.5 text-xs lg:h-7"
              aria-pressed={felPuncte === f.id}
              onClick={() => setFelPuncte(f.id)}
            >
              {f.nume}
            </Button>
          ))}
        </span>
      )}
      <span className="flex items-center gap-1.5">
        <i className="size-1.5 rounded-full bg-bilet" /> cu bilet
      </span>
      <span className="flex items-center gap-1.5">
        <i className="size-1.5 rounded-full bg-promenada" /> promenadă
      </span>
      {sim && sim.personal.length > 0 && (
        <span className="flex items-center gap-1.5">
          <i className="size-2 bg-angajat" /> angajați
        </span>
      )}
      {insigneAgent > 0 && (
        <span className="flex items-center gap-1.5">
          <span className={INSIGNA}>+N</span> angajați trimiși de agent
        </span>
      )}
      <span className="flex items-center gap-1.5">
        zonă goală
        <i className="h-1.5 w-14 rounded-full bg-linear-to-r from-lejer/15 to-lejer" />
        mai plină
      </span>
      <span className="flex items-center gap-1.5">
        <i className="size-1.5 rounded-full bg-aproape-plin" /> peste 80%
      </span>
      <span className="flex items-center gap-1.5">
        <i className="size-1.5 rounded-full bg-plin" /> peste capacitate
      </span>
    </div>
    <p className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted-foreground">
      <span>
        {toti
          ? "Pe hartă: toți oamenii din simulare, cu sau fără aplicație."
          : "Pe hartă: doar telefoanele cu aplicația, fără nume."}{" "}
        Cifrele zonelor sunt ce măsoară telefoanele, scalat la oameni.
      </span>
      {toti && (
        <span className="flex items-center gap-1 text-foreground">
          <FlaskConical aria-hidden className="size-3.5" /> Date simulate
        </span>
      )}
    </p>
    </>
    )}
    <div role="group" aria-label="Puncte de interes" className={cn("flex gap-1.5 overflow-x-auto py-1 sm:flex-wrap sm:overflow-visible", drum && "hidden")}>
      <Button
        variant={categorie === "toate" ? "default" : "secondary"}
        className="h-11 shrink-0 gap-1.5 px-3 text-xs lg:h-8"
        aria-pressed={categorie === "toate"}
        onClick={() => {
          setCategorie(categorie === "toate" ? null : "toate");
          setPunct(null);
        }}
      >
        Toate <span className="opacity-70">{PUNCTE_INTERES.length}</span>
      </Button>
      {CATEGORII.map((c) => (
        <Button
          key={c.id}
          ref={(el) => {
            if (el) categorii.current.set(c.id, el);
            else categorii.current.delete(c.id);
          }}
          variant={categorie === c.id ? "default" : "secondary"}
          className="h-11 shrink-0 gap-1.5 px-3 text-xs lg:h-8"
          aria-pressed={categorie === c.id}
          onClick={() => {
            setCategorie(categorie === c.id ? "toate" : c.id);
            setPunct(null);
          }}
        >
          <c.Icon aria-hidden /> {c.nume} <span className="opacity-70">{cate(c.id)}</span>
        </Button>
      ))}
    </div>
    </>
  );
});
