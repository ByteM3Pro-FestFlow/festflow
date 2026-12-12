"use client";

// Starea comună a demo-ului. Ceasul serii ține de browser și se împarte între taburile lui prin localStorage.
// Echipa (personalul și cererile) se ține în serverul panoului, prin /api/echipa, ca adminul de pe laptop și
// angajatul de pe telefon să vadă același lucru; fără el, rămâne tot în localStorage.
// Ține locul backend-ului: când există endpoint-urile pentru personal, se înlocuiește doar acest fișier.
import { useEffect, useState, useSyncExternalStore } from "react";
import type { Cerere } from "./cereri";
import { PERSONAL_INITIAL, type Personal } from "./personal";
import { SEARA_MIN } from "./program";

const CHEIE = "festflow-demo-v4";
const START = 320;

type Stare = {
  /** Ceasul serii: minutul `baza` la momentul real `laReal`, apoi `viteza` minute pe secundă. */
  ceas: { baza: number; laReal: number; viteza: number; ruleaza: boolean };
  personal: Personal;
  cereri: Cerere[];
};

const laInceput = (laReal: number, ruleaza: boolean): Stare => ({
  ceas: { baza: START, laReal, viteza: 1, ruleaza },
  personal: PERSONAL_INITIAL,
  cereri: [],
});
const PE_SERVER = laInceput(0, false);

let text: string | null = null;
let stare: Stare = PE_SERVER;
const ascultatori = new Set<() => void>();

function citeste(): Stare {
  let nou: string | null = text;
  try {
    nou = localStorage.getItem(CHEIE);
  } catch {
    // Fără localStorage, starea rămâne doar în acest tab.
  }
  if (nou !== null && nou !== text) {
    try {
      stare = JSON.parse(nou) as Stare;
      text = nou;
    } catch {
      // Conținut stricat: păstrăm ultima stare bună.
    }
  }
  return stare;
}

function scrie(noua: Stare) {
  stare = noua;
  text = JSON.stringify(noua);
  try {
    localStorage.setItem(CHEIE, text);
  } catch {
    // Vezi mai sus.
  }
  ascultatori.forEach((f) => f());
}

let ceasEchipa: ReturnType<typeof setInterval> | undefined;

function aboneaza(f: () => void) {
  ascultatori.add(f);
  window.addEventListener("storage", f);
  if (ascultatori.size === 1) {
    sincronizeaza();
    // Un tab ascuns nu mai întreabă serverul, dar tot trimite ce a rămas de trimis.
    ceasEchipa = setInterval(() => (!document.hidden || deTrimis.length > 0) && sincronizeaza(), LA_ECHIPA);
  }
  return () => {
    ascultatori.delete(f);
    window.removeEventListener("storage", f);
    if (ascultatori.size === 0) clearInterval(ceasEchipa);
  };
}

const minutLa = (c: Stare["ceas"], real: number) =>
  Math.min(SEARA_MIN, c.ruleaza ? c.baza + (Math.max(0, real - c.laReal) / 1000) * c.viteza : c.baza);

/** Minutul din seară, cu zecimale, pentru ce se mișcă la fiecare cadru. */
export const minutAcum = () => minutLa(citeste().ceas, Date.now());

type Echipa = Pick<Stare, "personal" | "cereri">;
type Schimbare = (s: Stare) => Partial<Stare>;
type Raspuns = { epoca: string; versiune: number; personal: Personal | null; cereri: Cerere[] };

const LA_ECHIPA = 1500;
/** Ultima echipă primită de la server; `null` cât timp nu a răspuns. */
let baza: (Echipa & { epoca: string; versiune: number }) | null = null;
/** Schimbările făcute aici și încă neajunse pe server, în ordine. Ce se vede este `baza` plus ele. */
const deTrimis: Schimbare[] = [];
let inLucru: Promise<void> | null = null;

function cuSchimbari(e: Echipa, schimbari: Schimbare[]): Echipa {
  let s: Stare = { ...citeste(), personal: e.personal, cereri: e.cereri };
  for (const f of schimbari) {
    const p = f(s);
    s = { ...s, personal: p.personal ?? s.personal, cereri: p.cereri ?? s.cereri };
  }
  return { personal: s.personal, cereri: s.cereri };
}

function primeste(r: Raspuns) {
  // Un răspuns mai vechi, sosit după unul mai nou.
  if (baza && r.epoca === baza.epoca && r.versiune < baza.versiune) return;
  // Un server abia pornit nu are încă echipă: toți pleacă de la cea de început.
  baza = { epoca: r.epoca, versiune: r.versiune, personal: r.personal ?? PERSONAL_INITIAL, cereri: r.cereri };
  const s = citeste();
  const noua = cuSchimbari(baza, deTrimis);
  if (JSON.stringify([noua.personal, noua.cereri]) !== JSON.stringify([s.personal, s.cereri])) scrie({ ...s, ...noua });
}

async function cere(corp?: object): Promise<{ respins: boolean; echipa: Raspuns } | null> {
  try {
    const r = await fetch("/api/echipa", {
      cache: "no-store",
      signal: AbortSignal.timeout(5000),
      ...(corp && { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(corp) }),
    });
    if (r.ok || r.status === 409) return { respins: !r.ok, echipa: await r.json() };
  } catch {
    // Fără legătură: tratat de cine a cerut.
  }
  return null;
}

/** Citește echipa de pe server și trimite ce s-a schimbat aici. La o cădere, schimbările așteaptă următoarea încercare. */
function sincronizeaza() {
  inLucru ??= (async () => {
    for (let incercari = 0; incercari < 5; incercari++) {
      if (!baza || deTrimis.length === 0) {
        const citit = await cere();
        if (!citit) return;
        primeste(citit.echipa);
        if (deTrimis.length === 0) return;
      }
      const cate = deTrimis.length;
      const { epoca, versiune } = baza!;
      const scris = await cere({ epoca, versiune, ...cuSchimbari(baza!, deTrimis.slice(0, cate)) });
      if (!scris) return;
      // Respinsă: altcineva a scris între timp, deci schimbările se refac peste echipa primită.
      if (!scris.respins) deTrimis.splice(0, cate);
      primeste(scris.echipa);
    }
  })().finally(() => {
    inLucru = null;
  });
}

export function schimba(f: Schimbare) {
  const s = citeste();
  const p = f(s);
  scrie({ ...s, ...p });
  if ("personal" in p || "cereri" in p) {
    deTrimis.push(f);
    sincronizeaza();
  }
}

export function schimbaCeasul(f: (minut: number) => Partial<Stare["ceas"]>) {
  schimba(({ ceas }) => {
    const acum = Date.now();
    const baza = minutLa(ceas, acum);
    return { ceas: { ...ceas, baza, laReal: acum, ...f(baza) } };
  });
}

/** Echipa la locurile de la început și nicio cerere, pe toate dispozitivele. */
export const reiaEchipa = () => schimba(() => ({ personal: PERSONAL_INITIAL, cereri: [] }));

/** Butonul adminului: seara de la început, cu tot cu echipă. */
export const reiaDemo = () => schimba(() => laInceput(Date.now(), true));

export function useDemo() {
  const s = useSyncExternalStore(aboneaza, citeste, () => PE_SERVER);
  const [acum, setAcum] = useState(0);

  useEffect(() => {
    // Prima deschidere sau o seară deja terminată: ceasul pornește de la început. Echipa e a tuturor
    // dispozitivelor, deci un telefon care abia a deschis pagina nu o atinge.
    const { ceas } = citeste();
    if (ceas.laReal === 0 || minutLa(ceas, Date.now()) >= SEARA_MIN) schimba(() => ({ ceas: laInceput(Date.now(), true).ceas }));
    const bate = () => setAcum(Date.now());
    const prima = setTimeout(bate, 0);
    const id = setInterval(bate, 500);
    return () => {
      clearTimeout(prima);
      clearInterval(id);
    };
  }, []);

  const timp = Math.floor(minutLa(s.ceas, acum));
  return { ...s, acum, timp, live: s.ceas.ruleaza && timp < SEARA_MIN };
}
