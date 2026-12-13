"use client";

import { Button } from "@/components/ui/button";
import type { Schimb } from "@/lib/agent/chat";
import type { Decizie } from "@/lib/agent/tipuri";
import { cn } from "@/lib/utils";

/** Textul unui mesaj: doar text (fără Markdown, HTML sau legături), cu rândurile lui; cuvintele lungi se rup. */
const TEXT = "text-sm whitespace-pre-wrap wrap-anywhere";
const FARA_MISCARE = "motion-reduce:transition-none motion-reduce:active:scale-100";
/** Anunțul neutru: contur, fără culoarea de încărcare sau de alertă. */
const ANUNT = "rounded-md border border-border px-3 py-2 text-sm text-muted-foreground";

export type PropsSchimb = {
  schimb: Schimb;
  /** „Încearcă din nou” se arată doar pe ultimul schimb, eșuat sau indisponibil. */
  poateReincerca: boolean;
  onReincearca: () => void;
  onSalveaza: () => void;
  onRenunta: () => void;
  /** Deciziile știute de pagină, ca citările să arate ora și titlul din flux. */
  decizii: Decizie[];
  onDecizie: (id: string) => void;
};

/** Un schimb: întrebarea omului în dreapta, răspunsul agentului în stânga, cu regula propusă și deciziile citate. */
export function SchimbChat({ schimb: s, poateReincerca, onReincearca, onSalveaza, onRenunta, decizii, onDecizie }: PropsSchimb) {
  const citate = s.stare === "gata" ? s.decizii.flatMap((id) => decizii.filter((d) => d.id === id)) : [];
  const inZbor = s.stare === "asteapta" || s.stare === "scrie";
  return (
    <li className="flex flex-col gap-3">
      <p className={cn(TEXT, "ml-auto max-w-[85%] rounded-lg bg-foreground/8 px-3 py-2")}>
        <span className="sr-only">Tu: </span>
        {s.intrebare}
      </p>

      <div className="flex flex-col gap-2" aria-busy={inZbor}>
        <p className="text-xs font-semibold text-muted-foreground">Agent</p>
        {s.stare === "asteapta" && <p className="text-sm text-muted-foreground">Agentul scrie…</p>}
        {s.raspuns !== "" && <p className={TEXT}>{s.raspuns}</p>}
        {s.stare === "oprit" && <p className="text-sm text-muted-foreground">Oprit.</p>}
        {s.stare === "esuat" && <p className="text-sm text-destructive">Răspunsul s-a oprit înainte de final.</p>}
        {s.stare === "indisponibil" && <p className={ANUNT}>Agentul nu este disponibil acum, deci nu poate răspunde.</p>}
        {poateReincerca && (
          <div>
            <Button variant="secondary" className={FARA_MISCARE} onClick={onReincearca}>
              Încearcă din nou
            </Button>
          </div>
        )}

        {s.regula && <RegulaPropusa text={s.regula.text} stare={s.regula.stare} onSalveaza={onSalveaza} onRenunta={onRenunta} />}

        {citate.length > 0 && (
          <div className="flex flex-col gap-1.5">
            <p className="text-xs font-semibold text-muted-foreground">Decizii pe care se sprijină răspunsul</p>
            <ul className="flex flex-wrap gap-1.5">
              {citate.map((d) => (
                <li key={d.id} className="max-w-full min-w-0">
                  <button
                    type="button"
                    onClick={() => onDecizie(d.id)}
                    className="flex min-h-7 max-w-full items-baseline gap-1.5 rounded-lg border border-foreground/8 px-2.5 py-1 text-left text-xs outline-none hover:border-foreground/15 focus-visible:ring-2 focus-visible:ring-ring"
                  >
                    <time className="shrink-0 font-mono text-muted-foreground">{d.laOra}</time>
                    {/* Titlul vine de la server: se rupe oriunde, ca un cuvânt lung să nu lărgească pagina. */}
                    <span className="min-w-0 wrap-anywhere">{d.rezumat}</span>
                  </button>
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>
    </li>
  );
}

function RegulaPropusa({
  text,
  stare,
  onSalveaza,
  onRenunta,
}: {
  text: string;
  stare: NonNullable<Schimb["regula"]>["stare"];
  onSalveaza: () => void;
  onRenunta: () => void;
}) {
  if (stare.fel === "renuntat") return <p className="text-sm text-muted-foreground">Regula nu a fost salvată.</p>;
  const seSalveaza = stare.fel === "se_salveaza";
  return (
    <div className="flex flex-col gap-2">
      <div role="group" aria-label="Regulă propusă" aria-busy={seSalveaza} className="flex flex-col gap-2.5 rounded-lg border border-border p-3">
        <p className="text-xs font-semibold text-muted-foreground">Regulă propusă</p>
        <p className={TEXT}>„{text}”</p>
        {stare.fel === "salvata" ? (
          <p role="status" className="text-sm">
            Salvată. O găsești în lista de reguli.
          </p>
        ) : (
          <div className="flex flex-wrap items-center gap-2">
            <Button className={FARA_MISCARE} disabled={seSalveaza} focusableWhenDisabled onClick={onSalveaza}>
              {seSalveaza ? "Se salvează…" : "Salvează ca regulă"}
            </Button>
            <Button variant="secondary" className={FARA_MISCARE} disabled={seSalveaza} focusableWhenDisabled onClick={onRenunta}>
              Nu salva
            </Button>
          </div>
        )}
      </div>
      {stare.fel === "eroare" && (
        <p role="alert" className="text-sm text-destructive">
          {stare.text}
        </p>
      )}
    </div>
  );
}
