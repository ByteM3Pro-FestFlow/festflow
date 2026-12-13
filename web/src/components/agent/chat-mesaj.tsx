"use client";

import { useEffect, useRef } from "react";
import { Button } from "@/components/ui/button";
import { type Schimb, textEsuat } from "@/lib/agent/chat";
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
  // Cât fereastra PIN-ului e deschisă, întrebarea nu a plecat: nu se arată nici „Agentul scrie…”, nici răspunsul.
  const inZbor = s.stare === "asteapta" || s.stare === "scrie";
  if (s.stare === "pin")
    return (
      <li className="flex flex-col gap-3">
        <p className={cn(TEXT, "ml-auto max-w-[85%] rounded-lg bg-foreground/8 px-3 py-2")}>
          <span className="sr-only">Tu: </span>
          {s.intrebare}
        </p>
      </li>
    );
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
        {s.stare === "esuat" && <p className="text-sm text-destructive">{textEsuat(s)}</p>}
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

/** Ce spune rândul de stare al regulii; gol cât regula așteaptă clicul omului. */
const TEXT_STARE_REGULA: Partial<Record<NonNullable<Schimb["regula"]>["stare"]["fel"], string>> = {
  se_salveaza: "Se salvează…",
  salvata: "Salvată în regulile agentului.",
  renuntat: "Regula nu a fost salvată.",
};

/**
 * Regula propusă. „Salvează ca regulă” și „Nu salva” mută focusul pe rândul de stare (`role="status"`), care rămâne
 * același element în toate stările, deci focusul nu cade niciodată pe pagină când butoanele dispar. Dacă salvarea nu
 * merge (eroare sau renunțare la PIN), focusul se întoarce pe „Salvează ca regulă”.
 */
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
  const randStare = useRef<HTMLParagraphElement>(null);
  const salveaza = useRef<HTMLButtonElement>(null);
  const inainte = useRef(stare.fel);
  const seSalveaza = stare.fel === "se_salveaza";
  const cuButoane = stare.fel === "propusa" || stare.fel === "eroare" || seSalveaza;

  useEffect(() => {
    const fost = inainte.current;
    inainte.current = stare.fel;
    if (fost !== "se_salveaza" || (stare.fel !== "eroare" && stare.fel !== "propusa")) return;
    // Doar dacă focusul a rămas aici (sau s-a pierdut): omul care a plecat în altă parte nu e mutat înapoi.
    const activ = document.activeElement;
    if (activ === randStare.current || activ === document.body || activ === null) salveaza.current?.focus();
  }, [stare.fel]);

  const muta = (f: () => void) => () => {
    randStare.current?.focus();
    f();
  };

  return (
    <div className="flex flex-col">
      {stare.fel !== "renuntat" && (
        <div role="group" aria-label="Regulă propusă" aria-busy={seSalveaza} className="flex flex-col gap-2.5 rounded-lg border border-border p-3">
          <p className="text-xs font-semibold text-muted-foreground">Regulă propusă</p>
          <p className={TEXT}>„{text}”</p>
          {cuButoane && (
            <div className="flex flex-wrap items-center gap-2">
              <Button ref={salveaza} className={FARA_MISCARE} disabled={seSalveaza} focusableWhenDisabled onClick={muta(onSalveaza)}>
                Salvează ca regulă
              </Button>
              <Button variant="secondary" className={FARA_MISCARE} disabled={seSalveaza} focusableWhenDisabled onClick={muta(onRenunta)}>
                Nu salva
              </Button>
            </div>
          )}
        </div>
      )}
      {/* Același element în toate stările: aici stă focusul după clic. Gol, nu ocupă loc. */}
      <p ref={randStare} tabIndex={-1} role="status" className="mt-2 text-sm text-muted-foreground outline-none empty:mt-0">
        {TEXT_STARE_REGULA[stare.fel] ?? ""}
      </p>
      {stare.fel === "eroare" && (
        <p role="alert" className="mt-2 text-sm text-destructive">
          {stare.text}
        </p>
      )}
    </div>
  );
}
