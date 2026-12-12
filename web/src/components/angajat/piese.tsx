import NumberFlow from "@number-flow/react";
import { type Cifra, type StareZona, afiseaza } from "@/lib/simulare";
import { cn } from "@/lib/utils";

/** O cifră care se derulează când se schimbă; textele („prea puțini”, „–”) nu au ce anima. */
export function Numar({ valoare }: { valoare: Cifra }) {
  if (!valoare || valoare < 10) return <>{afiseaza(valoare)}</>;
  return <NumberFlow value={valoare} locales="ro-RO" transformTiming={{ duration: 300, easing: "ease-out" }} />;
}

/** Cât de plină e zona, ca inel mare, cu cifra în mijloc. */
export function InelMare({ parte, className, children }: { parte: number; className: string; children: React.ReactNode }) {
  const lungime = 2 * Math.PI * 52;
  return (
    <div className="relative grid size-32 shrink-0 place-items-center">
      <svg viewBox="0 0 120 120" className="absolute inset-0 size-full -rotate-90" fill="none" strokeWidth="9" aria-hidden>
        <circle cx="60" cy="60" r="52" stroke="currentColor" strokeOpacity="0.08" />
        <circle
          cx="60"
          cy="60"
          r="52"
          strokeLinecap="round"
          stroke="currentColor"
          strokeDasharray={lungime}
          strokeDashoffset={lungime * (1 - Math.min(1, Math.max(0, parte)))}
          className={cn("transition-[stroke-dashoffset] duration-300", className)}
        />
      </svg>
      <div className="flex flex-col items-center">{children}</div>
    </div>
  );
}

/** Cum s-a schimbat publicul zonei: diferența în oameni din simulare sau doar direcția, de pe server. */
export function tendinta(t: StareZona["tendinta"]) {
  if (t === null) return "–";
  if (t === "up") return "crește";
  if (t === "down") return "scade";
  if (t === "flat" || Math.abs(t) < 10) return "stabil";
  return `${t > 0 ? "+" : "−"}${Math.abs(t).toLocaleString("ro-RO")}`;
}

/** Rândul mic de deasupra unui titlu: spune ce fel de card este. */
export function Eticheta({ children, className }: { children: React.ReactNode; className?: string }) {
  return <p className={cn("text-xs font-medium text-muted-foreground", className)}>{children}</p>;
}
