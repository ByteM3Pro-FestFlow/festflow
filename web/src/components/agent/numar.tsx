"use client";

import { useAgent } from "@/lib/agent/use-agent";

/**
 * Câte decizii așteaptă acceptul, lângă „Agent”: în bara laterală (`lista`) sau pe fila de jos (`fila`).
 * Zero nu arată nimic. Stă în componenta ei ca aplicația să nu citească datele agentului când secțiunea e oprită.
 */
export function AsteaptaAccept({ fel }: { fel: "lista" | "fila" }) {
  const { asteaptaAccept } = useAgent();
  if (asteaptaAccept === 0) return null;
  return (
    <span
      className={
        fel === "lista"
          ? "text-sm text-muted-foreground"
          : "absolute -top-1 -right-3 grid h-4 min-w-4 place-items-center rounded-full bg-destructive px-1 text-xs leading-none font-semibold text-background"
      }
    >
      {asteaptaAccept}
      <span className="sr-only"> decizii care așteaptă acceptul</span>
    </span>
  );
}
