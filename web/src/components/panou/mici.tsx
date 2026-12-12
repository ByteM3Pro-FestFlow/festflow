import { SEARA_MIN } from "@/lib/program";
import type { PunctCurba } from "@/lib/simulare";

/** Evoluția din ultimele două ore, fără axe: arată doar dacă cifra urcă sau coboară. */
export function Tendinta({ valori, culoare }: { valori: number[]; culoare: string }) {
  const maxim = Math.max(...valori);
  const minim = Math.min(...valori);
  if (valori.length < 2 || maxim === 0) return null;
  const x = (i: number) => 2 + (i / (valori.length - 1)) * 66;
  const y = (v: number) => (maxim === minim ? 12 : 21 - ((v - minim) / (maxim - minim)) * 18);
  const drum = valori.map((v, i) => {
    if (i === 0) return `M${x(0)} ${y(v)}`;
    const mijloc = (x(i - 1) + x(i)) / 2;
    return `C${mijloc} ${y(valori[i - 1])} ${mijloc} ${y(v)} ${x(i)} ${y(v)}`;
  });
  return (
    <svg viewBox="0 0 70 24" className="h-6 w-12 shrink-0 sm:w-17.5" fill="none" role="img" aria-label="Ultimele două ore">
      <path d={drum.join(" ")} stroke={culoare} strokeWidth="1.8" strokeLinecap="round" />
    </svg>
  );
}

/** Cât de plină e o zonă, ca inel. */
export function Inel({ parte, className }: { parte: number; className: string }) {
  const lungime = 2 * Math.PI * 18;
  return (
    <svg viewBox="0 0 46 46" className="size-9 shrink-0 -rotate-90 sm:size-11.5" fill="none" strokeWidth="3.5" aria-hidden>
      <circle cx="23" cy="23" r="18" stroke="currentColor" strokeOpacity="0.1" />
      <circle
        cx="23"
        cy="23"
        r="18"
        strokeLinecap="round"
        stroke="currentColor"
        strokeDasharray={lungime}
        strokeDashoffset={lungime * (1 - Math.min(1, parte))}
        className={`transition-[stroke-dashoffset] duration-700 ${className}`}
      />
    </svg>
  );
}

/** Silueta publicului din spatele barei de timp: se vede dintr-o privire unde e vârful serii. */
export function Silueta({ puncte }: { puncte: PunctCurba[] }) {
  const valori = puncte.map((p) => ({ x: (p.min / SEARA_MIN) * 1000, v: p.masurat ?? p.corectat ?? 0 }));
  const maxim = Math.max(1, ...valori.map((p) => p.v));
  const y = (v: number) => 22 - (v / maxim) * 20;
  return (
    <svg viewBox="0 0 1000 22" preserveAspectRatio="none" className="pointer-events-none absolute inset-0 size-full" aria-hidden>
      <defs>
        <linearGradient id="silueta" x1="0" x2="1" y1="0" y2="0">
          <stop offset="0" stopColor="var(--promenada)" stopOpacity={0.14} />
          <stop offset="0.58" stopColor="var(--primary)" stopOpacity={0.24} />
          <stop offset="1" stopColor="var(--ff-glow)" stopOpacity={0.1} />
        </linearGradient>
      </defs>
      <path d={`M0 22 ${valori.map((p) => `L${p.x} ${y(p.v)}`).join(" ")} L1000 22 Z`} fill="url(#silueta)" />
    </svg>
  );
}
