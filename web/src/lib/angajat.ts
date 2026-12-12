"use client";

// Cine folosește acest tab. Ține de tab (sessionStorage), ca mai mulți angajați să poată fi testați deodată.
import { useSyncExternalStore } from "react";
import type { Angajat } from "./cereri";

const CHEIE = "festflow-angajat-v1";
const ascultatori = new Set<() => void>();
let text: string | null = null;
let angajat: Angajat | null = null;

function citeste() {
  try {
    const nou = sessionStorage.getItem(CHEIE);
    if (nou !== text) {
      text = nou;
      angajat = nou ? (JSON.parse(nou) as Angajat) : null;
    }
  } catch {
    // Fără sessionStorage, rămâne valoarea din memorie.
  }
  return angajat;
}

export function seteazaAngajat(a: Angajat | null) {
  angajat = a;
  text = a && JSON.stringify(a);
  try {
    if (text) sessionStorage.setItem(CHEIE, text);
    else sessionStorage.removeItem(CHEIE);
  } catch {
    // Vezi mai sus.
  }
  ascultatori.forEach((f) => f());
}

export function useAngajat() {
  return useSyncExternalStore(
    (f) => {
      ascultatori.add(f);
      return () => ascultatori.delete(f);
    },
    citeste,
    () => null,
  );
}
