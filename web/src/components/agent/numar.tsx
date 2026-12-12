"use client";

import { useAgent } from "@/lib/agent/use-agent";
import { textDeciziiAsteapta } from "@/lib/agent/text";

/** Id-ul numelui accesibil al butonului „Agent”, în bara laterală și pe fila de jos (`aria-labelledby`). */
export const NUME_AGENT = { lista: "agent-nume-lista", fila: "agent-nume-fila" } as const;

/**
 * Câte decizii așteaptă acceptul, lângă „Agent”: în bara laterală (`lista`) sau pe fila de jos (`fila`). Cifra se vede,
 * dar nu se citește; cititorul de ecran citește numele butonului dintr-un text ascuns, „Agent, 1 decizie așteaptă
 * acceptul”, legat cu `aria-labelledby` (fără el, între „Agent” și virgulă ar apărea o pauză). Zero nu arată nicio
 * cifră, iar numele rămâne „Agent”. Stă în componenta ei ca aplicația să nu citească datele agentului când secțiunea
 * e oprită.
 */
export function AsteaptaAccept({ fel, nume }: { fel: "lista" | "fila"; nume: string }) {
  const { asteaptaAccept } = useAgent();
  return (
    <>
      <span id={NUME_AGENT[fel]} className="sr-only">
        {asteaptaAccept > 0 ? `${nume}, ${textDeciziiAsteapta(asteaptaAccept)}` : nume}
      </span>
      {asteaptaAccept > 0 && (
        <span
          aria-hidden
          className={
            fel === "lista"
              ? "text-sm text-muted-foreground"
              : "absolute -top-1 -right-3 grid h-4 min-w-4 place-items-center rounded-full bg-destructive px-1 text-xs leading-none font-semibold text-background"
          }
        >
          {asteaptaAccept}
        </span>
      )}
    </>
  );
}
