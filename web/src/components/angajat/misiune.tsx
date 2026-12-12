"use client";

import { useMemo, useState } from "react";
import { AnimatePresence, motion } from "motion/react";
import { Check, CircleCheck, Footprints, MapPin, Megaphone, Users, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { type Cerere, raspunde } from "@/lib/cereri";
import { drumIntre } from "@/lib/drum";
import type { ZonaId } from "@/lib/harta";
import { nivel } from "@/lib/incarcare";
import type { Personal } from "@/lib/personal";
import { ora } from "@/lib/program";
import type { StareZona } from "@/lib/simulare";
import { schimba } from "@/lib/stare-demo";
import { type Tura, locPromovare, numeZona } from "@/lib/tura";
import { cn } from "@/lib/utils";
import { HartaMica } from "./harta-mica";
import { Eticheta } from "./piese";

const metri = (m: number) => `${Math.round(m / 10) * 10} m`;
const aparitie = {
  layout: true,
  initial: { opacity: 0, y: 18, scale: 0.97 },
  animate: { opacity: 1, y: 0, scale: 1 },
  exit: { opacity: 0, scale: 0.97, transition: { duration: 0.15 } },
  transition: { type: "spring", stiffness: 380, damping: 30 },
} as const;

/** Schița incintei și, sub ea, de unde până unde și cât durează pe jos. */
function Drum({ de, la }: { de: ZonaId; la: ZonaId }) {
  const drum = useMemo(() => drumIntre(de, la), [de, la]);
  return (
    <div className="flex flex-col gap-2">
      <HartaMica
        de={de}
        la={la}
        drum={drum?.linie ?? null}
        eticheta={drum ? `Drumul pe alei de la ${numeZona(de)} la ${numeZona(la)}` : `${numeZona(la)} pe harta incintei`}
      />
      <p className="flex flex-wrap items-center gap-x-2 gap-y-1 text-sm">
        {drum ? (
          <>
            <i aria-hidden className="size-2 rounded-full bg-angajat" /> {numeZona(de)}
            <span aria-hidden className="text-muted-foreground">→</span>
            <i aria-hidden className="size-2 rounded-full bg-primary" /> {numeZona(la)}
            <span className="ml-auto flex items-center gap-1.5 font-medium">
              <Footprints aria-hidden className="size-4 text-primary" /> cam {drum.minute} min pe jos
              <span className="font-normal text-muted-foreground">· {metri(drum.metri)}</span>
            </span>
          </>
        ) : (
          <>
            <MapPin aria-hidden className="size-4 text-primary" /> {numeZona(la)}, marcată cu roz pe hartă
          </>
        )}
      </p>
    </div>
  );
}

function Intrebare({ cerere, tura, zona, prezenti }: { cerere: Cerere; tura: Tura; zona?: StareZona; prezenti: number }) {
  const ales = cerere.raspunsuri.find((r) => r.id === tura.eu.id)?.poate;
  const trimite = (poate: boolean) =>
    schimba(({ cereri }) => ({
      cereri: cereri.map((c) => (c.id === cerere.id ? raspunde(c, tura.eu, poate, Date.now()) : c)),
    }));
  const n = zona && zona.incarcare !== null ? nivel(zona.incarcare) : null;
  const lipsa = zona?.necesar ? zona.necesar - prezenti : 0;
  const asteapta = ales === undefined;
  return (
    <motion.li {...aparitie} className="relative">
      {/* Lumina din spate cheamă privirea doar cât întrebarea nu are răspuns. */}
      {asteapta && <div aria-hidden className="absolute -inset-1.5 rounded-xl bg-linear-135 from-primary/45 via-(--ff-glow)/30 to-angajat/45 blur-xl motion-safe:animate-pulse" />}
      <div className={cn("relative rounded-xl p-px", asteapta ? "bg-linear-135 from-primary via-(--ff-glow) to-angajat" : "bg-foreground/15")}>
        <div className="flex flex-col gap-4 rounded-[calc(var(--radius-xl)-1px)] bg-card p-4">
          <div className="flex flex-col gap-1.5">
            <div className="flex items-center justify-between gap-2">
              <Eticheta className={cn("flex items-center gap-2", asteapta && "text-primary")}>
                <span aria-hidden className="relative flex size-2">
                  {asteapta && <i className="absolute size-full rounded-full bg-primary motion-safe:animate-ping" />}
                  <i className="relative size-2 rounded-full bg-primary" />
                </span>
                {asteapta ? "E nevoie de tine" : "Ai răspuns"}
              </Eticheta>
              <span className="font-mono text-xs text-muted-foreground">trimisă la {ora(cerere.trimisa)}</span>
            </div>
            <h2 className="font-heading text-2xl">
              {cerere.promovare ? `Poți promova ${cerere.numeZona}?` : `Poți merge la ${cerere.numeZona}?`}
            </h2>
            {cerere.promovare ? (
              <p className="flex items-start gap-2 text-base text-muted-foreground">
                <Megaphone aria-hidden className="mt-0.5 size-4 shrink-0 text-primary" />
                Stai la {cerere.promovare.numeLoc} și inviți oamenii la {cerere.numeZona}, care a pierdut public.
              </p>
            ) : (
              (n || lipsa > 0) && (
                <ul className="flex flex-wrap gap-2 text-sm">
                  {n && zona?.incarcare != null && (
                    <li className="flex items-center gap-1.5 rounded-full bg-foreground/5 px-3 py-1 ring-1 ring-foreground/8">
                      <n.Icon aria-hidden className={cn("size-4", n.text)} /> {Math.round(zona.incarcare * 100)}% din capacitate
                    </li>
                  )}
                  {lipsa > 0 && (
                    <li className="flex items-center gap-1.5 rounded-full bg-foreground/5 px-3 py-1 ring-1 ring-foreground/8">
                      <Users aria-hidden className="size-4 text-angajat" /> {lipsa === 1 ? "lipsește un angajat" : `lipsesc ${lipsa} angajați`}
                    </li>
                  )}
                </ul>
              )
            )}
          </div>
          <Drum de={tura.zona} la={locPromovare(cerere) ?? cerere.zona} />
          <div role="group" aria-label={`Răspuns pentru ${cerere.numeZona}`} className="grid grid-cols-2 gap-3">
            <Button variant={ales === true ? "default" : "outline"} aria-pressed={ales === true} className="h-14 text-base" onClick={() => trimite(true)}>
              <Check /> {cerere.promovare ? "Pot" : "Pot merge"}
            </Button>
            <Button variant={ales === false ? "default" : "outline"} aria-pressed={ales === false} className="h-14 text-base" onClick={() => trimite(false)}>
              <X /> Nu pot
            </Button>
          </div>
          <p role="status" className="text-sm text-muted-foreground">
            {ales === undefined
              ? "Pleci doar după ce confirmă adminul."
              : `${ales ? "Ai răspuns că poți. Rămâi pe loc până confirmă adminul." : "Ai răspuns că nu poți."} Te poți răzgândi până atunci.`}
          </p>
        </div>
      </div>
    </motion.li>
  );
}

/** Ce s-a hotărât după ce angajatul a spus că poate: pleacă, rămâne sau s-a încheiat misiunea. */
function Hotarare({ ultima, tura, onInchide }: { ultima: NonNullable<Tura["ultima"]>; tura: Tura; onInchide: () => void }) {
  const { cerere, ales, dinZona } = ultima;
  const incheiata = cerere.promovare?.terminata;
  const pleaca = ales && !incheiata;
  return (
    <motion.li {...aparitie} className={cn("flex flex-col gap-4 rounded-xl bg-card p-4 ring-1", pleaca ? "ring-primary/45" : "ring-foreground/8")}>
      <div className="flex flex-col gap-1.5">
        <Eticheta className={cn("flex items-center gap-2", pleaca && "text-primary")}>
          <CircleCheck aria-hidden className="size-4" /> {pleaca ? "Confirmat de admin" : incheiata ? "Misiune încheiată" : "Nu mai e nevoie"}
        </Eticheta>
        <h2 role="status" className="font-heading text-2xl">
          {!ales
            ? `Rămâi ${tura.mobil ? "disponibil" : `la ${numeZona(tura.zona)}`}`
            : !cerere.promovare
              ? `Mergi la ${cerere.numeZona}`
              : incheiata
                ? "Mulțumim!"
                : `Mergi la ${cerere.promovare.numeLoc}`}
        </h2>
        <p className="text-base text-muted-foreground">
          {!ales
            ? `Pentru ${cerere.numeZona} au fost aleși colegii care au răspuns primii.`
            : !cerere.promovare
              ? "De acum ții de zona asta. Colegii de acolo te așteaptă."
              : incheiata
                ? `Misiunea pentru ${cerere.numeZona} s-a încheiat. Ești din nou disponibil.`
                : `Invită oamenii la ${cerere.numeZona} și spune-le ce găsesc acolo. Nu promitem recompense.`}
        </p>
      </div>
      {pleaca && <Drum de={dinZona} la={locPromovare(cerere) ?? cerere.zona} />}
      {/* O misiune de promovare în curs se încheie doar din panoul adminului. */}
      {(!cerere.promovare || incheiata || !ales) && (
        <Button variant="outline" className="h-12 text-base" onClick={onInchide}>
          <Check /> {pleaca ? "Am ajuns" : "Am înțeles"}
        </Button>
      )}
    </motion.li>
  );
}

export function Misiune({ tura, zone, personal }: { tura: Tura; zone: StareZona[]; personal: Personal }) {
  // Ce a citit deja angajatul; ține doar de acest ecran.
  const [inchise, setInchise] = useState<number[]>([]);
  const { deschise, ultima } = tura;
  const hotarare = deschise.length === 0 && ultima && !inchise.includes(ultima.cerere.id) ? ultima : null;
  return (
    <ul aria-label="Cereri pentru tine" className="flex flex-col gap-3">
      <AnimatePresence mode="popLayout" initial={false}>
        {deschise.map((c) => (
          <Intrebare key={c.id} cerere={c} tura={tura} zona={zone.find((z) => z.id === c.zona)} prezenti={personal[c.zona] ?? 0} />
        ))}
        {hotarare && (
          <Hotarare key={`hotarare-${hotarare.cerere.id}`} ultima={hotarare} tura={tura} onInchide={() => setInchise((v) => [...v, hotarare.cerere.id])} />
        )}
        {deschise.length === 0 && !hotarare && (
          <motion.li key="liniste" {...aparitie} className="flex items-center gap-3 rounded-xl bg-card/80 p-4 ring-1 ring-foreground/8">
            <span className="grid size-10 shrink-0 place-items-center rounded-full bg-angajat/15 text-angajat">
              <CircleCheck aria-hidden className="size-5" />
            </span>
            <span>
              <span className="block text-base font-medium">{tura.ocupat ? "Ești în misiune" : "Ești unde trebuie"}</span>
              <span className="block text-sm text-muted-foreground">
                {tura.ocupat
                  ? "Când adminul încheie misiunea, vezi aici."
                  : "Când e nevoie de tine în altă parte, vezi aici unde și pe unde ajungi."}
              </span>
            </span>
          </motion.li>
        )}
      </AnimatePresence>
    </ul>
  );
}
