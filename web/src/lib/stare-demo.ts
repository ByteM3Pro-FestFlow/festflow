"use client";

// Starea comună a demo-ului, împărțită între taburile aceluiași browser prin localStorage.
// Ține locul backend-ului: când există endpoint-urile pentru personal, se înlocuiește doar acest fișier.
import { useEffect, useState, useSyncExternalStore } from "react";
import type { Cerere } from "./cereri";
import { PERSONAL_INITIAL, type Personal } from "./personal";
import { SEARA_MIN } from "./program";

const CHEIE = "festflow-demo-v2";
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

function aboneaza(f: () => void) {
  ascultatori.add(f);
  window.addEventListener("storage", f);
  return () => {
    ascultatori.delete(f);
    window.removeEventListener("storage", f);
  };
}

const minutLa = (c: Stare["ceas"], real: number) =>
  Math.min(SEARA_MIN, c.ruleaza ? c.baza + (Math.max(0, real - c.laReal) / 1000) * c.viteza : c.baza);

/** Minutul din seară, cu zecimale, pentru ce se mișcă la fiecare cadru. */
export const minutAcum = () => minutLa(citeste().ceas, Date.now());

export function schimba(f: (s: Stare) => Partial<Stare>) {
  const s = citeste();
  scrie({ ...s, ...f(s) });
}

export function schimbaCeasul(f: (minut: number) => Partial<Stare["ceas"]>) {
  schimba(({ ceas }) => {
    const acum = Date.now();
    const baza = minutLa(ceas, acum);
    return { ceas: { ...ceas, baza, laReal: acum, ...f(baza) } };
  });
}

export const reiaDemo = () => scrie(laInceput(Date.now(), true));

export function useDemo() {
  const s = useSyncExternalStore(aboneaza, citeste, () => PE_SERVER);
  const [acum, setAcum] = useState(0);

  useEffect(() => {
    // Prima deschidere sau o seară deja terminată: pornește de la început.
    const { ceas } = citeste();
    if (ceas.laReal === 0 || minutLa(ceas, Date.now()) >= SEARA_MIN) reiaDemo();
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
