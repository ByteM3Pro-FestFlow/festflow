"use client";

// Piesele mici ale panoului de control: comutator, cursor, listă, secțiune.
import { useState } from "react";
import { ChevronDown } from "lucide-react";
import { Slider } from "@/components/ui/slider";
import { cn } from "@/lib/utils";

export const CAMP =
  "h-11 w-full min-w-0 rounded-md border border-input bg-background px-2 text-base outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-50";

export function Comutator({ nume, pornit, onSchimba, nota }: { nume: string; pornit: boolean; onSchimba: (v: boolean) => void; nota?: string }) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={pornit}
      onClick={() => onSchimba(!pornit)}
      className="flex min-h-11 w-full items-center gap-3 rounded-md text-left text-sm outline-none focus-visible:ring-2 focus-visible:ring-ring"
    >
      <span className="min-w-0 flex-1">
        <span className="block font-medium">{nume}</span>
        {nota && <span className="block text-muted-foreground">{nota}</span>}
      </span>
      <span aria-hidden className={cn("flex h-6 w-10 shrink-0 items-center rounded-full p-0.5 transition-colors", pornit ? "bg-primary" : "bg-input")}>
        <span className={cn("size-5 rounded-full bg-foreground transition-transform", pornit && "translate-x-4 bg-primary-foreground")} />
      </span>
    </button>
  );
}

const cifra = (n: number) => n.toLocaleString("ro-RO", { maximumFractionDigits: 2 });

/** Un cursor care trimite valoarea abia când e lăsat, nu la fiecare pixel. */
export function Reglaj({
  nume, valoare, min, max, pas = 1, unitate = "", nota, onSchimba,
}: {
  nume: string; valoare: number; min: number; max: number; pas?: number; unitate?: string; nota?: string; onSchimba: (v: number) => void;
}) {
  const [tras, setTras] = useState<number | null>(null);
  const v = tras ?? valoare;
  return (
    <div className="flex flex-col gap-1 py-1.5" title={nota}>
      <div className="flex justify-between gap-3 text-sm">
        <span>{nume}</span>
        <span className="font-mono whitespace-nowrap tabular-nums">
          {cifra(v)} {unitate}
        </span>
      </div>
      <Slider
        aria-label={nume}
        value={v}
        min={min}
        max={max}
        step={pas}
        onValueChange={(x) => setTras(Array.isArray(x) ? x[0] : (x as number))}
        onValueCommitted={(x) => {
          setTras(null);
          onSchimba(Array.isArray(x) ? x[0] : (x as number));
        }}
        className="py-2"
      />
    </div>
  );
}

export function Lista({
  nume, valoare, optiuni, onSchimba, ascuns = false,
}: {
  nume: string; valoare: string; optiuni: { value: string; label: string }[]; onSchimba: (v: string) => void;
  /** Eticheta rămâne doar pentru cititoarele de ecran. */
  ascuns?: boolean;
}) {
  return (
    <label className="flex min-w-0 flex-1 flex-col gap-1 text-sm">
      <span className={cn(ascuns && "sr-only")}>{nume}</span>
      <select value={valoare} onChange={(e) => onSchimba(e.target.value)} className={CAMP}>
        {optiuni.map((o) => (
          <option key={o.value} value={o.value}>
            {o.label}
          </option>
        ))}
      </select>
    </label>
  );
}

export function Sectiune({ titlu, nota, deschisa = false, children }: { titlu: string; nota?: React.ReactNode; deschisa?: boolean; children: React.ReactNode }) {
  return (
    <details open={deschisa} className="group border-b last:border-0">
      <summary className="flex min-h-12 cursor-pointer list-none items-center gap-2 rounded-md outline-none focus-visible:ring-2 focus-visible:ring-ring [&::-webkit-details-marker]:hidden">
        <span className="flex-1 font-medium">{titlu}</span>
        {nota !== undefined && <span className="text-sm text-muted-foreground">{nota}</span>}
        <ChevronDown aria-hidden className="size-4 text-muted-foreground transition-transform group-open:rotate-180" />
      </summary>
      <div className="flex flex-col gap-3 pb-4">{children}</div>
    </details>
  );
}
