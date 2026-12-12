"use client";

import { useState } from "react";
import { ArrowRight, FlaskConical } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Marca } from "@/components/vederi";
import { seteazaAngajat } from "@/lib/angajat";
import { nivel } from "@/lib/incarcare";
import { MOBILI } from "@/lib/personal";
import type { StareZona } from "@/lib/simulare";
import { cn } from "@/lib/utils";

// `randomUUID` există doar pe HTTPS sau pe localhost; deschisă de pe telefon prin adresa din rețea a laptopului,
// pagina are doar `getRandomValues`.
const idNou = () =>
  crypto.randomUUID?.() ?? Array.from(crypto.getRandomValues(new Uint8Array(16)), (b) => b.toString(16).padStart(2, "0")).join("");

/** Fără cont și fără parolă, ca în restul demo-ului: prenumele și zona ajung ca angajatul să primească cererile lui. */
export function Intrare({ zone }: { zone: StareZona[] }) {
  const [zona, setZona] = useState("scena-centrala");
  const variante = [
    ...zone.map((z) => ({ id: z.id, nume: z.nume, nota: z.incarcare === null ? "acces liber" : `${Math.round(z.incarcare * 100)}% plină`, incarcare: z.incarcare })),
    { id: MOBILI, nume: "Fără zonă fixă", nota: "mergi unde e nevoie", incarcare: null },
  ];
  return (
    <main className="mx-auto flex min-h-svh w-full max-w-md flex-col gap-6 px-4 pt-[calc(1.5rem+env(safe-area-inset-top))] pb-[calc(1.5rem+env(safe-area-inset-bottom))]">
      <div className="flex items-center justify-between">
        <Marca />
        <span className="flex items-center gap-1.5 rounded-full border border-foreground/8 bg-card/80 px-3 py-1 text-xs text-muted-foreground">
          <FlaskConical aria-hidden className="size-3" /> Date simulate
        </span>
      </div>
      <div className="mt-4">
        <p className="text-sm font-medium text-angajat">Aplicația angajatului</p>
        <h2 className="mt-1 font-heading text-4xl">Intră în tură</h2>
        <p className="mt-2 text-base text-muted-foreground">
          Vezi cât de plină e zona ta și afli pe loc când e nevoie de tine în altă parte.
        </p>
      </div>
      <form
        className="flex flex-1 flex-col gap-5"
        onSubmit={(e) => {
          e.preventDefault();
          const nume = String(new FormData(e.currentTarget).get("nume")).trim();
          if (nume) seteazaAngajat({ id: idNou(), nume, zona });
        }}
      >
        <label className="flex flex-col gap-1.5 text-sm" htmlFor="angajat-nume">
          Prenume
          <input
            id="angajat-nume"
            name="nume"
            required
            maxLength={40}
            autoComplete="off"
            enterKeyHint="go"
            className="h-12 w-full rounded-md border border-foreground/8 bg-foreground/3 px-4 text-[16px] outline-none transition-[border-color,box-shadow] focus-visible:border-primary focus-visible:ring-3 focus-visible:ring-ring/25"
          />
        </label>
        <fieldset className="flex flex-col gap-1.5">
          <legend className="mb-1.5 text-sm">Unde lucrezi în seara asta</legend>
          <div className="grid grid-cols-2 gap-2">
            {variante.map((v) => {
              const n = v.incarcare === null ? null : nivel(v.incarcare);
              return (
                <label
                  key={v.id}
                  className={cn(
                    "flex min-h-14 cursor-pointer flex-col justify-center rounded-lg px-3 py-2 ring-1 transition has-focus-visible:ring-2 has-focus-visible:ring-ring",
                    zona === v.id ? "bg-angajat/15 ring-angajat" : "bg-foreground/3 ring-foreground/8 hover:ring-foreground/20",
                    v.id === MOBILI && "col-span-2",
                  )}
                >
                  <input type="radio" name="zona" value={v.id} checked={zona === v.id} onChange={() => setZona(v.id)} className="sr-only" />
                  <span className="truncate text-base font-medium">{v.nume}</span>
                  <span className="flex items-center gap-1.5 text-xs text-muted-foreground">
                    {n && <i aria-hidden className={cn("size-1.5 rounded-full", n.bara)} />}
                    {v.nota}
                  </span>
                </label>
              );
            })}
          </div>
        </fieldset>
        <div className="sticky bottom-[calc(1rem+env(safe-area-inset-bottom))] mt-auto flex flex-col gap-3">
          <Button type="submit" className="h-14 text-base">
            Începe tura <ArrowRight />
          </Button>
          <p className="text-center text-xs text-muted-foreground">Demo cu date simulate, fără parolă.</p>
        </div>
      </form>
    </main>
  );
}
