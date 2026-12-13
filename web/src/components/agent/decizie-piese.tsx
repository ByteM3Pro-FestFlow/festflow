"use client";

// Piesele comune cardului din flux și inspectorului: eticheta stării și butoanele unei decizii.
import { Button } from "@/components/ui/button";
import { CATALOG_HARTA } from "@/lib/agent/catalog-harta";
import { type Comanda, type Eticheta, TEXT_COMANDA, butoane, tintaFocus } from "@/lib/agent/flux";
import { locDeAratat } from "@/lib/agent/harta";
import type { ComenziAgent, Decizie, Loc } from "@/lib/agent/tipuri";
import type { Selectie } from "@/lib/simulator";
import { cn } from "@/lib/utils";
import { useZbor } from "./decizie-zbor";

/** Id-ul butonului care alege cardul unei decizii. */
export const idCard = (decizieId: string) => `flux-alege-${decizieId}`;
/** Titlul inspectorului; primește focusul (are `tabIndex={-1}`) când ținta lui nu mai există. */
export const ID_TITLU_INSPECTOR = "inspector-titlu";
/** Opțiunea aleasă din filtrul fluxului: ultima rezervă pentru focus, care există mereu. */
export const ID_FILTRU = "flux-filtru";

/**
 * Mută focusul pe primul element din listă care mai există, dar doar dacă focusul s-a pierdut (e pe `<body>`), după
 * ce React a scos din pagină elementul care îl avea. Așa focusul nu ajunge niciodată pe `<body>`.
 */
export function recupereazaFocus(candidati: string[]) {
  requestAnimationFrame(() => {
    const activ = document.activeElement;
    if (activ && activ !== document.body) return;
    const id = tintaFocus(candidati, (x) => document.getElementById(x) !== null);
    if (id) document.getElementById(id)?.focus();
  });
}

/**
 * Cine arată locul unei decizii pe harta panoului; lipsește când secțiunea „Agent” stă singură, fără hartă. Primește și
 * ce să aleagă pe hartă, deja potrivit cu catalogul ei, ca aplicația să nu încarce codul agentului cu secțiunea oprită.
 */
export type LaLoc = (decizie: Decizie, loc: Loc, selectie: Selectie) => void;

/** Locul deciziei, dacă harta îl poate arăta și există cine să-l arate. */
export const locPeHarta = (d: Decizie, onLoc?: LaLoc) => (onLoc ? locDeAratat(d, CATALOG_HARTA) : null);

/**
 * „Arată pe hartă”: un buton de text liniștit, în culoarea rândului cu ora și locul, după un „·”, ca să se citească
 * „21:36 · Acces rapid Vest · Arată pe hartă”. Accentul rămâne al acțiunii principale. Fără loc arătabil, nu apare.
 */
export function ButonHarta({ decizie, onLoc, className }: { decizie: Decizie; onLoc?: LaLoc; className?: string }) {
  const pe = locPeHarta(decizie, onLoc);
  if (!pe || !onLoc) return null;
  return (
    <span className="text-muted-foreground">
      <span aria-hidden> · </span>
      <button
        type="button"
        onClick={() => onLoc(decizie, pe.loc, pe.selectie)}
        className={cn(
          "rounded-sm text-muted-foreground outline-none hover:text-foreground hover:underline focus-visible:text-foreground focus-visible:underline focus-visible:ring-2 focus-visible:ring-ring",
          className,
        )}
      >
        Arată pe hartă<span className="sr-only">: {pe.loc.nume}</span>
      </button>
    </span>
  );
}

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
 * `revino` sunt id-urile, în ordine, unde merge focusul când butoanele dispar după o comandă reușită.
 * `alerta`: mesajul unei comenzi eșuate se anunță (`role="alert"`) doar într-un loc: în inspector când decizia e deschisă
 * acolo, altfel pe card.
 */
export function ButoaneDecizie({
  decizie,
  comenzi,
  revino,
  alerta,
  className,
}: {
  decizie: Decizie;
  comenzi: Pick<ComenziAgent, "accepta" | "respinge" | "anuleaza">;
  revino: string[];
  alerta: boolean;
  className?: string;
}) {
  const { stare, ruleaza } = useZbor();
  const oferite = butoane(decizie);
  const inZbor = stare.inZbor[decizie.id];
  const eroare = stare.erori[decizie.id];
  if (!oferite.accepta && !oferite.respinge && !oferite.anuleaza && !eroare) return null;

  const apasa = async (c: Comanda) => {
    const r = await ruleaza(decizie.id, c, () => comenzi[c](decizie.id));
    if (r?.ok) recupereazaFocus(revino);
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
        <p role={alerta ? "alert" : undefined} className="text-sm text-destructive">
          {eroare}
        </p>
      )}
    </div>
  );
}
