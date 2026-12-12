"use client";

import { motion, useReducedMotion } from "motion/react";
import { ROTIRE } from "@/components/panou/harta";
import { inMetri } from "@/lib/drum";
import { PERIMETRU, type Punct, ZONE, type ZonaId, elemente } from "@/lib/harta";

// Aceeași rotire ca harta mare, ca angajatul să recunoască locurile.
const UNGHI = (ROTIRE * Math.PI) / 180;
const rotit = (p: Punct): Punct => {
  const [e, n] = inMetri(p);
  return [e * Math.cos(UNGHI) - n * Math.sin(UNGHI), -(e * Math.sin(UNGHI) + n * Math.cos(UNGHI))];
};
const margini = PERIMETRU.geometry.coordinates[0].map(rotit);
const X0 = Math.min(...margini.map((p) => p[0]));
const Y0 = Math.min(...margini.map((p) => p[1]));
const LATIME = Math.max(...margini.map((p) => p[0])) - X0;
const INALTIME = Math.max(...margini.map((p) => p[1])) - Y0;
const MARGINE = 14;
const pe = (p: Punct) => {
  const [x, y] = rotit(p);
  return `${(x - X0 + MARGINE).toFixed(1)},${(y - Y0 + MARGINE).toFixed(1)}`;
};
const linie = (puncte: Punct[]) => puncte.map(pe).join(" ");

const ALEI = elemente("path").map((a) => ({ id: a.properties.id, puncte: linie(a.geometry.coordinates) }));
const ZONE_DESENATE = ZONE.filter((z) => z.capacitate !== null).map((z) => ({ id: z.id, puncte: linie(z.contur) }));
const CONTUR = linie(PERIMETRU.geometry.coordinates[0]);

/**
 * Incinta, mică, cu zona din care pleacă angajatul, zona în care e chemat și drumul pe alei dintre ele.
 * Nu arată oameni: e doar o schiță de orientare.
 */
export function HartaMica({ de, la, drum, eticheta }: { de: ZonaId | null; la: ZonaId | null; drum: Punct[] | null; eticheta: string }) {
  const linistit = useReducedMotion();
  const capat = drum && { start: pe(drum[0]).split(","), final: pe(drum[drum.length - 1]).split(",") };
  return (
    <svg
      viewBox={`0 0 ${LATIME + 2 * MARGINE} ${INALTIME + 2 * MARGINE}`}
      role="img"
      aria-label={eticheta}
      className="w-full rounded-lg bg-background/60 text-foreground ring-1 ring-foreground/8 caroiaj"
    >
      <polygon points={CONTUR} fill="currentColor" fillOpacity="0.025" stroke="currentColor" strokeOpacity="0.2" strokeDasharray="5 5" />
      {ALEI.map((a) => (
        <polyline key={a.id} points={a.puncte} fill="none" stroke="var(--input)" strokeWidth="5" strokeLinecap="round" strokeLinejoin="round" opacity="0.55" />
      ))}
      {ZONE_DESENATE.map((z) => {
        const culoare = z.id === la ? "var(--primary)" : z.id === de ? "var(--angajat)" : null;
        return (
          <polygon
            key={z.id}
            points={z.puncte}
            fill={culoare ?? "currentColor"}
            fillOpacity={culoare ? 0.26 : 0.05}
            stroke={culoare ?? "currentColor"}
            strokeOpacity={culoare ? 1 : 0.14}
            strokeWidth={culoare ? 2.5 : 1}
            strokeLinejoin="round"
          />
        );
      })}
      {drum && capat && (
        <>
          <polyline points={linie(drum)} fill="none" stroke="var(--background)" strokeWidth="9" strokeLinecap="round" strokeLinejoin="round" opacity="0.7" />
          <motion.polyline
            points={linie(drum)}
            fill="none"
            stroke="var(--primary)"
            strokeWidth="4.5"
            strokeLinecap="round"
            strokeLinejoin="round"
            strokeDasharray="2 11"
            animate={linistit ? undefined : { strokeDashoffset: [0, -26] }}
            transition={{ repeat: Infinity, duration: 1.1, ease: "linear" }}
          />
          <circle cx={capat.start[0]} cy={capat.start[1]} r="7" fill="var(--angajat)" stroke="var(--background)" strokeWidth="2.5" />
          <motion.circle
            cx={capat.final[0]}
            cy={capat.final[1]}
            fill="none"
            stroke="var(--primary)"
            strokeWidth="2"
            initial={{ r: 8, opacity: 0.9 }}
            animate={linistit ? undefined : { r: [8, 22], opacity: [0.9, 0] }}
            transition={{ repeat: Infinity, duration: 1.6, ease: "easeOut" }}
          />
          <circle cx={capat.final[0]} cy={capat.final[1]} r="7" fill="var(--primary)" stroke="var(--background)" strokeWidth="2.5" />
        </>
      )}
    </svg>
  );
}
