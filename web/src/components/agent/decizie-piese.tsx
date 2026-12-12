"use client";

// Piesele comune cardului din flux și inspectorului: eticheta stării și butoanele unei decizii.
import { Button } from "@/components/ui/button";
import { type Comanda, type Eticheta, TEXT_COMANDA, butoane } from "@/lib/agent/flux";
import type { ComenziAgent, Decizie } from "@/lib/agent/tipuri";
import { cn } from "@/lib/utils";
import { useZbor } from "./decizie-zbor";

const CULOARE_TON = { accent: "font-medium text-primary", eroare: "text-destructive", discret: "text-muted-foreground" } as const;

/**
 * Eticheta stării, ca text: doar „Așteaptă acceptul” are culoarea de accent; termenul de după ea rămâne discret,
 * iar nota (o anulare refuzată) stă pe rândul de sub etichetă.
 */
export function EtichetaStare({ e, className }: { e: Eticheta; className?: string }) {
  return (
    <span className={className}>
      <span className={CULOARE_TON[e.ton]}>{e.text}</span>
      {e.detaliu && <span className="text-muted-foreground"> · {e.detaliu}</span>}
      {e.nota && <span className="block text-muted-foreground">{e.nota}</span>}
    </span>
  );
}

// Butoanele nu au tranziții sub mișcare redusă.
const FARA_MISCARE = "motion-reduce:transition-none motion-reduce:active:scale-100 aria-disabled:opacity-50";

/**
 * Butoanele unei decizii: Acceptă și Respinge pentru o propunere, Anulează pentru ce s-a aplicat. Cât o comandă e în
 * zbor, toate butoanele deciziei sunt inactive (și cele din inspector), iar cel apăsat spune ce face.
 * `revino` este id-ul elementului care primește focusul când butoanele dispar după o comandă reușită.
 */
export function ButoaneDecizie({
  decizie,
  comenzi,
  revino,
  className,
}: {
  decizie: Decizie;
  comenzi: Pick<ComenziAgent, "accepta" | "respinge" | "anuleaza">;
  revino: string;
  className?: string;
}) {
  const { stare, ruleaza } = useZbor();
  const oferite = butoane(decizie);
  const inZbor = stare.inZbor[decizie.id];
  const eroare = stare.erori[decizie.id];
  if (!oferite.accepta && !oferite.respinge && !oferite.anuleaza && !eroare) return null;

  const apasa = async (c: Comanda) => {
    const r = await ruleaza(decizie.id, c, () => comenzi[c](decizie.id));
    if (r?.ok)
      requestAnimationFrame(() => {
        if (!document.activeElement || document.activeElement === document.body) document.getElementById(revino)?.focus();
      });
  };

  const buton = (c: Comanda, principal: boolean) => (
    <Button
      key={c}
      variant={principal ? "default" : "secondary"}
      className={cn(FARA_MISCARE, !principal && "bg-muted")}
      disabled={inZbor !== undefined}
      focusableWhenDisabled
      onClick={() => apasa(c)}
    >
      {inZbor === c ? TEXT_COMANDA[c].inZbor : TEXT_COMANDA[c].gata}
    </Button>
  );

  return (
    <div className={cn("flex flex-col gap-2", className)}>
      {(oferite.accepta || oferite.respinge || oferite.anuleaza) && (
        <div className="flex flex-wrap gap-2" aria-busy={inZbor !== undefined}>
          {oferite.accepta && buton("accepta", true)}
          {oferite.respinge && buton("respinge", false)}
          {oferite.anuleaza && buton("anuleaza", false)}
        </div>
      )}
      {eroare && (
        <p role="alert" className="text-sm text-destructive">
          {eroare}
        </p>
      )}
    </div>
  );
}
