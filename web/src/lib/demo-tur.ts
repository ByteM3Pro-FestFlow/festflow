"use client";

// Cel care rulează turul demo. Stă în afara paginilor, ca starea de modul, deci trecerea între Urmărire, Admin și
// Angajat nu îl oprește; bara din layout îl citește cu `useTur`.
import { useSyncExternalStore } from "react";
import { PASI, VITEZA_CALMA, type Pas } from "./demo";
import { CONTINUA_AGENT, INCHEIERE, INCHEIERE_TINE, OPRESTE_CEASUL, PORNIRE_AGENT, citesteMomente, finalul, legenda, type Moment } from "./demo-agent";
import type { Comanda, StareSim } from "./simulator";

export type Tur = {
  /** `confirmare`: bara întreabă înainte să repornească seara. `gata`: turul s-a încheiat, bara arată cum a rămas. */
  faza: "oprit" | "confirmare" | "merge" | "pauza" | "gata";
  pas: number;
  /** Cât din așteptarea pasului a trecut, între 0 și 1. */
  progres: number;
  /** De ce stă turul pe loc; se șterge la următoarea comandă reușită. */
  eroare: string | null;
  cerePin: boolean;
  /** Ora serii, din starea simulatorului. */
  ceas: string | null;
  /** `clasic`: pașii din `PASI`, care conduc seara. `agent`: seara agentului, pe care turul doar o povestește (`demo-agent.ts`). */
  fel: "clasic" | "agent";
  /** Turul agentului: textul de pe bară; `null` până sosesc prima stare și primul `hello` ale rulării lui. */
  legenda: string | null;
};

const INITIAL: Tur = { faza: "oprit", pas: 0, progres: 0, eroare: null, cerePin: false, ceas: null, fel: "clasic", legenda: null };
const BATAIE = 250;
/** După atâta timp fără nicio stare de la simulator, turul se oprește pe loc în loc să aștepte degeaba. */
const FARA_STARE = 8000;
const NU_RASPUNDE = "Simulatorul nu răspunde.";

let tur = INITIAL;
const ascultatori = new Set<() => void>();
const pune = (schimbare: Partial<Tur>) => {
  tur = { ...tur, ...schimbare };
  for (const f of ascultatori) f();
};

let flux: EventSource | null = null;
let ceas: ReturnType<typeof setInterval> | undefined;
let stare: StareSim | null = null;
let ultimaStare = 0;
/** Rularea pornită de acest tur; alta înseamnă că seara a fost repornită din altă parte. */
let rulare: number | null = null;
/** Comenzile pasului care nu au plecat încă; „Continuă” le reia de unde au rămas. */
let deTrimis: Comanda[] = [];
let trimit = false;
let scurs = 0;
let deLa = 0;
let ultimaViteza = 0;
/** Fiecare pornire sau oprire schimbă numărul, ca un răspuns întârziat al turului vechi să nu îl miște pe cel nou. */
let generatie = 0;
/** Ultimul `hello`: rularea și momentele ei. Turul agentului le folosește doar pe cele ale rulării pornite de el. */
let salut: { run_id: number; momente: Moment[] } | null = null;
/** Turul agentului a trecut de ultimul moment: ceasul stă, iar textul de încheiere rămâne pe bară până se termină turul. */
let incheiat = false;

/** Doar pentru teste: `localStorage["festflow-demo-ritm"] = "4"` scurtează de patru ori așteptările în secunde reale. */
function ritm() {
  const n = Number(globalThis.localStorage?.getItem("festflow-demo-ritm"));
  return n > 0 ? n : 1;
}

type Raspuns = { ok: true; rezultat: Record<string, unknown> } | { ok: false; mesaj: string; pin: boolean };

async function trimite(c: Comanda): Promise<Raspuns> {
  try {
    const r = await fetch("/api/server/simulator", {
      method: "POST",
      headers: { "Content-Type": "application/json", "x-control-pin": sessionStorage.getItem("festflow-pin") ?? "" },
      body: JSON.stringify(c),
    });
    if (r.status === 401) return { ok: false, mesaj: "Turul are nevoie de PIN-ul operatorului.", pin: true };
    const raspuns = await r.json().catch(() => null);
    if (!raspuns) return { ok: false, mesaj: `Serverul panoului a refuzat comanda (${r.status}).`, pin: false };
    if (raspuns.type === "error") {
      // Fără legătură cu simulatorul, serverul panoului răspunde tot cu `error`; sala vede un singur mesaj.
      const mut = /nu răspunde|nu a răspuns|întrerupt/.test(raspuns.message);
      return { ok: false, mesaj: mut ? NU_RASPUNDE : `Simulatorul a refuzat comanda: ${raspuns.message}`, pin: false };
    }
    return { ok: true, rezultat: raspuns.result ?? {} };
  } catch {
    return { ok: false, mesaj: "Panoul nu ajunge la server.", pin: false };
  }
}

function asculta() {
  if (flux) return;
  ultimaStare = Date.now();
  flux = new EventSource("/api/server/simulator");
  flux.addEventListener("status", (e) => {
    stare = JSON.parse((e as MessageEvent).data);
    ultimaStare = Date.now();
    if (stare && tur.ceas !== stare.clock.local) pune({ ceas: stare.clock.local });
  });
  flux.addEventListener("legatura", (e) => {
    if (!JSON.parse((e as MessageEvent).data).activa) stare = null;
  });
  flux.addEventListener("hello", (e) => {
    const { run_id, moments } = JSON.parse((e as MessageEvent).data);
    salut = { run_id, momente: citesteMomente(moments) };
    // Două tururi pornite deodată: cel care vede o rulare care nu e a lui se retrage fără să mai trimită nimic.
    if (rulare !== null && run_id !== rulare && (tur.faza === "merge" || tur.faza === "pauza")) {
      incheie("Seara a fost repornită din altă parte, așa că turul s-a oprit.");
    }
  });
}

function incheie(eroare: string | null) {
  generatie++;
  clearInterval(ceas);
  ceas = undefined;
  flux?.close();
  flux = null;
  stare = null;
  rulare = null;
  salut = null;
  incheiat = false;
  deTrimis = [];
  trimit = false;
  pune({ faza: "gata", eroare, cerePin: false, progres: eroare ? tur.progres : 1 });
}

/** Trimite, pe rând, comenzile rămase ale pasului. La primul refuz turul stă pe loc și spune de ce. */
async function goleste() {
  if (trimit) return;
  trimit = true;
  const a = generatie;
  while (deTrimis.length > 0) {
    const r = await trimite(deTrimis[0]);
    if (a !== generatie) return;
    if (!r.ok) {
      trimit = false;
      return pune({ faza: "pauza", eroare: r.mesaj, cerePin: r.pin });
    }
    if (deTrimis[0].cmd === "restart") rulare = typeof r.rezultat.run_id === "number" ? r.rezultat.run_id : null;
    deTrimis.shift();
  }
  trimit = false;
  ultimaStare = Date.now();
  if (tur.eroare || tur.cerePin) pune({ eroare: null, cerePin: false });
}

function intra(pas: number) {
  if (pas >= PASI.length) return incheie(null);
  const comenzi = PASI[pas].comenzi;
  deTrimis = typeof comenzi === "function" ? comenzi(stare) : [...comenzi];
  scurs = 0;
  deLa = stare?.t ?? 0;
  pune({ faza: "merge", pas, progres: 0, eroare: null, cerePin: false });
  void goleste();
}

function gataPasul(p: Pas): [boolean, number] {
  const r = ritm();
  const limita = p.celMult !== undefined && scurs >= p.celMult / (p.panaLa !== undefined ? 1 : r);
  if (p.panaLa !== undefined) {
    const t = stare?.t ?? deLa;
    return [t >= p.panaLa || limita, p.panaLa > deLa ? (t - deLa) / (p.panaLa - deLa) : 1];
  }
  if (p.panaCand) return [(stare !== null && p.panaCand(stare)) || limita, scurs / ((p.celMult ?? 30) / r)];
  const tine = (p.tine ?? 5) / r;
  return [scurs >= tine, scurs / tine];
}

/**
 * O bătaie a turului agentului: nu trimite nicio viteză și niciun eveniment, doar schimbă textul când ceasul serii trece
 * de o graniță. După ultimul moment oprește ceasul, lasă încheierea pe bară câteva secunde și se termină.
 */
function bataieAgent() {
  // Doar starea rulării pornite de tur: una mai veche, cu altă oră, ar sări peste momente.
  if (!stare || rulare === null || stare.run_id !== rulare || salut?.run_id !== rulare) return;
  const momente = salut.momente;
  const l = legenda(momente, stare.t);
  const progres = Math.max(0, Math.min(1, stare.t / finalul(momente)));
  if (l.panaLa !== null) {
    if (tur.legenda !== l.text || tur.progres !== progres) pune({ legenda: l.text, progres });
    return;
  }
  incheiat = true;
  pune({ legenda: INCHEIERE, progres: 1 });
  const a = generatie;
  void trimite(OPRESTE_CEASUL).then((r) => {
    if (a !== generatie) return;
    if (!r.ok) return incheie(`Turul s-a încheiat, dar ceasul nu a putut fi oprit. ${r.mesaj}`);
    setTimeout(() => {
      if (a !== generatie) return;
      incheie(null);
      pune(INITIAL);
    }, (INCHEIERE_TINE * 1000) / ritm());
  });
}

function bataie() {
  if (tur.faza !== "merge" || trimit || deTrimis.length > 0 || incheiat) return;
  const acum = Date.now();
  if (acum - ultimaStare > FARA_STARE) return pune({ faza: "pauza", eroare: NU_RASPUNDE });
  if (tur.fel === "agent") return bataieAgent();
  const p = PASI[tur.pas];
  // Scenariul își schimbă singur viteza la anumite ore, iar altcineva poate opri ceasul; pasul le pune la loc.
  if (stare && (stare.clock.speed !== p.viteza || !stare.clock.running) && !stare.clock.finished && acum - ultimaViteza > 2000) {
    ultimaViteza = acum;
    deTrimis = [{ cmd: "clock", running: true, speed: p.viteza }];
    return void goleste();
  }
  scurs += BATAIE / 1000;
  const [gata, progres] = gataPasul(p);
  if (gata || stare?.clock.finished) return intra(tur.pas + 1);
  pune({ progres: Math.max(0, Math.min(1, progres)) });
}

export const comenziTur = {
  /**
   * Primul clic doar întreabă: turul repornește seara pentru toți cei care o urmăresc. Cu `agent` (secțiunea „Agent”
   * pornită pe pagina de unde s-a apăsat), turul este seara agentului; altfel, pașii din `PASI`.
   */
  cere(agent = false) {
    if (tur.faza === "oprit" || tur.faza === "gata") pune({ ...INITIAL, faza: "confirmare", fel: agent ? "agent" : "clasic" });
  },
  porneste() {
    if (tur.faza !== "confirmare") return;
    generatie++;
    rulare = null;
    incheiat = false;
    asculta();
    clearInterval(ceas);
    ceas = setInterval(bataie, BATAIE);
    if (tur.fel === "clasic") return intra(0);
    deTrimis = [...PORNIRE_AGENT];
    pune({ faza: "merge", progres: 0, eroare: null, cerePin: false, legenda: null });
    void goleste();
  },
  pauza() {
    if (tur.faza !== "merge") return;
    pune({ faza: "pauza" });
    // Seara stă și ea pe loc, altfel ar trece pe lângă momentul despre care se vorbește.
    void trimite({ cmd: "clock", running: false }).then((r) => !r.ok && tur.faza === "pauza" && pune({ eroare: r.mesaj, cerePin: r.pin }));
  },
  continua() {
    if (tur.faza !== "pauza") return;
    ultimaStare = Date.now();
    ultimaViteza = Date.now();
    // Ceasul repornește odată cu turul; dacă simulatorul tot nu răspunde, turul rămâne în pauză și spune de ce.
    // Turul agentului nu dă viteza: ceasul merge mai departe la a scenariului.
    deTrimis = [...deTrimis, tur.fel === "agent" ? CONTINUA_AGENT : { cmd: "clock", running: true, speed: PASI[tur.pas].viteza }];
    pune({ faza: "merge", eroare: null });
    void goleste();
  },
  urmatorul() {
    // Turul agentului urmează ceasul serii: nu are pași de sărit.
    if ((tur.faza !== "merge" && tur.faza !== "pauza") || tur.fel === "agent") return;
    generatie++;
    trimit = false;
    ultimaStare = Date.now();
    ultimaViteza = 0;
    intra(tur.pas + 1);
  },
  /** Lasă simularea cum e în clipa aceea, la viteza calmă. Turul agentului doar tace: ceasul și viteza rămân ale serii. */
  async opreste() {
    if (tur.faza === "confirmare") return pune(INITIAL);
    if (tur.faza !== "merge" && tur.faza !== "pauza") return;
    incheie(null);
    if (tur.fel === "agent") return pune(INITIAL);
    const a = generatie;
    const r = await trimite({ cmd: "clock", running: true, speed: VITEZA_CALMA });
    if (a !== generatie) return;
    pune(r.ok ? INITIAL : { eroare: `Turul s-a oprit, dar viteza nu a putut fi pusă la ${VITEZA_CALMA}×. ${r.mesaj}` });
  },
  inchide() {
    if (tur.faza === "gata") pune(INITIAL);
  },
  punePin(pin: string) {
    sessionStorage.setItem("festflow-pin", pin);
    comenziTur.continua();
  },
};

const aboneaza = (f: () => void) => {
  ascultatori.add(f);
  return () => ascultatori.delete(f);
};

export const useTur = () => useSyncExternalStore(aboneaza, () => tur, () => INITIAL);
