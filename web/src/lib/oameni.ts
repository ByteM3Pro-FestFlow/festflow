"use client";

// Toți oamenii din simulare, pentru hartă: /api/server/simulator?oameni. Pozițiile nu trec prin starea React; harta
// le citește la fiecare cadru din `oameniAcum`.
import { useSyncExternalStore } from "react";
import { type Salut, type Transformare, transformare } from "./simulator";

/** Un cadru de poziții, în metrii simulatorului: fiecare om alunecă din `de` în `la` cât ține `durata`. */
export type Oameni = { n: number; de: Float32Array; la: Float32Array; bilet: Uint8Array; inceput: number; durata: number };

/** Peste atâția metri între două cadre, omul nu alunecă, ci apare direct în locul nou. */
const SALT = 150;
const stare = { oameni: null as Oameni | null, loc: null as Transformare | null };
const abonati = new Set<() => void>();
let flux: EventSource | null = null;
let sunt = false;
let randuri = new Map<number, number>();
let sosit = 0;

/** Ce desenează harta acum; `oameni` lipsește cât simulatorul nu trimite nimic. */
export const oameniAcum = () => stare;

function anunta() {
  const acum = stare.oameni !== null && stare.loc !== null;
  if (acum === sunt) return;
  sunt = acum;
  for (const f of abonati) f();
}

function primeste({ n, date }: { n: number; date: string }) {
  const acum = performance.now();
  const text = atob(date);
  if (text.length !== 9 * n) return;
  const octeti = new Uint8Array(text.length);
  for (let i = 0; i < text.length; i++) octeti[i] = text.charCodeAt(i);
  const ids = new Uint32Array(octeti.buffer, 0, n);
  const xy = new Int16Array(octeti.buffer, 4 * n, 2 * n);
  const vechi = stare.oameni;
  const t = vechi ? Math.min(1, (acum - vechi.inceput) / vechi.durata) : 1;
  const de = new Float32Array(2 * n);
  const la = new Float32Array(2 * n);
  const noi = new Map<number, number>();
  for (let i = 0; i < n; i++) {
    const x = (la[2 * i] = xy[2 * i] / 10);
    const y = (la[2 * i + 1] = xy[2 * i + 1] / 10);
    const j = vechi ? randuri.get(ids[i]) : undefined;
    // De unde se vede acum, nu de unde ar fi trebuit să ajungă: altfel ar sări la fiecare cadru.
    const dx = j === undefined ? x : vechi!.de[2 * j] + (vechi!.la[2 * j] - vechi!.de[2 * j]) * t;
    const dy = j === undefined ? y : vechi!.de[2 * j + 1] + (vechi!.la[2 * j + 1] - vechi!.de[2 * j + 1]) * t;
    const departe = Math.abs(dx - x) > SALT || Math.abs(dy - y) > SALT;
    de[2 * i] = departe ? x : dx;
    de[2 * i + 1] = departe ? y : dy;
    noi.set(ids[i], i);
  }
  randuri = noi;
  // Alunecarea ține cât a trecut între ultimele două cadre, ca mișcarea să nu se oprească între ele.
  const durata = vechi ? Math.min(1500, Math.max(250, acum - sosit)) : 0;
  sosit = acum;
  stare.oameni = { n, de, la, bilet: new Uint8Array(octeti.buffer, 8 * n, n), inceput: acum, durata };
  anunta();
}

function goleste() {
  stare.oameni = null;
  randuri = new Map();
  anunta();
}

function aboneaza(f: () => void) {
  abonati.add(f);
  if (!flux) {
    // Fără antete proprii, `EventSource` ajunge și se reconectează singur.
    flux = new EventSource("/api/server/simulator?oameni");
    flux.addEventListener("hello", (e) => {
      stare.loc = transformare((JSON.parse((e as MessageEvent).data) as Salut).map.gates);
      anunta();
    });
    flux.addEventListener("oameni", (e) => primeste(JSON.parse((e as MessageEvent).data)));
    flux.addEventListener("legatura", (e) => !JSON.parse((e as MessageEvent).data).activa && goleste());
    flux.onerror = goleste;
  }
  return () => {
    abonati.delete(f);
    if (abonati.size > 0) return;
    flux?.close();
    flux = null;
    goleste();
  };
}

/** Adevărat cât simulatorul trimite oamenii; altfel harta rămâne la telefoanele cu aplicația. */
export const useOameni = () => useSyncExternalStore(aboneaza, () => sunt, () => false);
