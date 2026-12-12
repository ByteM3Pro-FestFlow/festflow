"use client";

import { useMemo, useState } from "react";
import { BellRing, Check, CircleCheck, Footprints, MapPin, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { type Cerere, raspunde } from "@/lib/cereri";
import { drumIntre } from "@/lib/drum";
import type { ZonaId } from "@/lib/harta";
import type { Personal } from "@/lib/personal";
import { ora } from "@/lib/program";
import type { StareZona } from "@/lib/simulare";
import { schimba } from "@/lib/stare-demo";
import { type Tura, locPromovare, numeZona } from "@/lib/tura";
import { cn } from "@/lib/utils";
import { HartaMica } from "./harta-mica";
import { Eticheta } from "./piese";

const metri = (m: number) => `${Math.round(m / 10) * 10} m`;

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
      {drum ? (
        <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-sm">
          <dt className="text-muted-foreground">De la</dt>
          <dd className="flex items-center gap-2">
            <i aria-hidden className="size-2 rounded-full bg-angajat" /> {numeZona(de)}
          </dd>
          <dt className="text-muted-foreground">Până la</dt>
          <dd className="flex items-center gap-2">
            <i aria-hidden className="size-2 rounded-full bg-primary" /> {numeZona(la)}
          </dd>
          <dt className="text-muted-foreground">Pe jos</dt>
          <dd className="flex items-center gap-2">
            <Footprints aria-hidden className="size-4 text-muted-foreground" /> cam {drum.minute} min
            <span className="text-muted-foreground">· {metri(drum.metri)}</span>
          </dd>
        </dl>
      ) : (
        <p className="flex items-center gap-2 text-sm">
          <MapPin aria-hidden className="size-4 text-primary" /> {numeZona(la)}, marcată pe hartă
        </p>
      )}
    </div>
  );
}

/** De ce e chemat: cât de plină e zona și câți colegi lipsesc, într-o propoziție. */
function motiv(cerere: Cerere, zona: StareZona | undefined, prezenti: number) {
  if (cerere.promovare) return `Stai la ${cerere.promovare.numeLoc} și inviți oamenii la ${cerere.numeZona}, care a pierdut public.`;
  const lipsa = zona?.necesar ? zona.necesar - prezenti : 0;
  const parti = [
    zona?.incarcare != null && `Zona e la ${Math.round(zona.incarcare * 100)}% din capacitate`,
    lipsa > 0 && (lipsa === 1 ? "lipsește un angajat" : `lipsesc ${lipsa} angajați`),
  ].filter(Boolean);
  return parti.length > 0 ? `${parti.join(" și ")}.` : null;
}

function Intrebare({ cerere, tura, zona, prezenti }: { cerere: Cerere; tura: Tura; zona?: StareZona; prezenti: number }) {
  const ales = cerere.raspunsuri.find((r) => r.id === tura.eu.id)?.poate;
  const trimite = (poate: boolean) =>
    schimba(({ cereri }) => ({
      cereri: cereri.map((c) => (c.id === cerere.id ? raspunde(c, tura.eu, poate, Date.now()) : c)),
    }));
  const de = motiv(cerere, zona, prezenti);
  return (
    <li className={cn("flex flex-col gap-4 rounded-xl p-4 ring-1", ales === undefined ? "bg-primary/10 ring-primary/35" : "bg-card ring-foreground/8")}>
      <div className="flex flex-col gap-1">
        <div className="flex items-center justify-between gap-2">
          <Eticheta className={cn("flex items-center gap-1.5", ales === undefined && "text-primary")}>
            <BellRing aria-hidden className="size-3.5" /> {ales === undefined ? "Cerere de la admin" : "Ai răspuns"}
          </Eticheta>
          <time className="font-mono text-xs text-muted-foreground">{ora(cerere.trimisa)}</time>
        </div>
        <h2 className="font-heading text-2xl">{cerere.promovare ? `Poți promova ${cerere.numeZona}?` : `Poți merge la ${cerere.numeZona}?`}</h2>
        {de && <p className="text-sm text-muted-foreground">{de}</p>}
      </div>
      <Drum de={tura.zona} la={locPromovare(cerere) ?? cerere.zona} />
      <div role="group" aria-label={`Răspuns pentru ${cerere.numeZona}`} className="grid grid-cols-2 gap-2">
        {/* O singură acțiune principală: „Pot”. După un „Nu pot”, răspunsul dat rămâne cel marcat. */}
        <Button variant={ales === false ? "outline" : "default"} aria-pressed={ales === true} className="h-11 text-base" onClick={() => trimite(true)}>
          {ales === true && <Check />} {cerere.promovare ? "Pot" : "Pot merge"}
        </Button>
        <Button
          variant="outline"
          aria-pressed={ales === false}
          className={cn("h-11 text-base", ales === false && "border-transparent bg-foreground text-background hover:text-background")}
          onClick={() => trimite(false)}
        >
          {ales === false ? <Check /> : <X />} Nu pot
        </Button>
      </div>
      <p role="status" className="text-xs text-muted-foreground">
        {ales === undefined
          ? "Pleci doar după ce confirmă adminul."
          : `${ales ? "Rămâi pe loc până confirmă adminul." : "Ai răspuns că nu poți."} Te poți răzgândi până atunci.`}
      </p>
    </li>
  );
}

/** Ce s-a hotărât după ce angajatul a spus că poate: pleacă, rămâne sau s-a încheiat misiunea. */
function Hotarare({ ultima, tura, onInchide }: { ultima: NonNullable<Tura["ultima"]>; tura: Tura; onInchide: () => void }) {
  const { cerere, ales, dinZona } = ultima;
  const incheiata = cerere.promovare?.terminata;
  const pleaca = ales && !incheiata;
  return (
    <li className={cn("flex flex-col gap-4 rounded-xl p-4 ring-1", pleaca ? "bg-primary/10 ring-primary/35" : "bg-card ring-foreground/8")}>
      <div className="flex flex-col gap-1">
        <Eticheta className={cn("flex items-center gap-1.5", pleaca && "text-primary")}>
          <CircleCheck aria-hidden className="size-3.5" /> {pleaca ? "Confirmat de admin" : incheiata ? "Misiune încheiată" : "Nu mai e nevoie"}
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
        <p className="text-sm text-muted-foreground">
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
        <Button variant={pleaca ? "default" : "outline"} className="h-11 text-base" onClick={onInchide}>
          {pleaca ? "Am ajuns" : "Am înțeles"}
        </Button>
      )}
    </li>
  );
}

export function Misiune({ tura, zone, personal }: { tura: Tura; zone: StareZona[]; personal: Personal }) {
  // Ce a citit deja angajatul; ține doar de acest ecran.
  const [inchise, setInchise] = useState<number[]>([]);
  const { deschise, ultima } = tura;
  const hotarare = deschise.length === 0 && ultima && !inchise.includes(ultima.cerere.id) ? ultima : null;
  return (
    <ul aria-label="Cereri pentru tine" className="flex flex-col gap-3">
      {deschise.map((c) => (
        <Intrebare key={c.id} cerere={c} tura={tura} zona={zone.find((z) => z.id === c.zona)} prezenti={personal[c.zona] ?? 0} />
      ))}
      {hotarare && <Hotarare ultima={hotarare} tura={tura} onInchide={() => setInchise((v) => [...v, hotarare.cerere.id])} />}
      {deschise.length === 0 && !hotarare && (
        <li className="flex items-center gap-3 rounded-xl bg-card p-4 ring-1 ring-foreground/8">
          <CircleCheck aria-hidden className="size-5 shrink-0 text-muted-foreground" />
          <span>
            <span className="block text-base font-medium">{tura.ocupat ? "Ești în misiune" : "Nicio cerere pentru tine"}</span>
            <span className="block text-sm text-muted-foreground">
              {tura.ocupat ? "Când adminul încheie misiunea, vezi aici." : "Când e nevoie de tine în altă parte, vezi aici unde și pe unde ajungi."}
            </span>
          </span>
        </li>
      )}
    </ul>
  );
}
