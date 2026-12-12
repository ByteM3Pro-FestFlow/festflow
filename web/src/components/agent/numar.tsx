"use client";

import { useAgent } from "@/lib/agent/use-agent";
import { textDeciziiAsteapta } from "@/lib/agent/text";

/**
 * Câte decizii așteaptă acceptul, lângă „Agent”: în bara laterală (`lista`) sau pe fila de jos (`fila`, doar cifra
 * vizibilă, lângă pictogramă). `nume` este textul pentru cititorul de ecran, pus după numele filei, ca fila să se
 * citească „Agent, 1 decizie așteaptă acceptul”. Zero nu arată nimic. Stă în componenta ei ca aplicația să nu
 * citească datele agentului când secțiunea e oprită.
 */
export function AsteaptaAccept({ fel }: { fel: "lista" | "fila" | "nume" }) {
  const { asteaptaAccept } = useAgent();
  if (asteaptaAccept === 0) return null;
  const text = `, ${textDeciziiAsteapta(asteaptaAccept)}`;
  if (fel === "nume") return <span className="sr-only">{text}</span>;
  return (
    <span
      className={
        fel === "lista"
          ? "text-sm text-muted-foreground"
          : "absolute -top-1 -right-3 grid h-4 min-w-4 place-items-center rounded-full bg-destructive px-1 text-xs leading-none font-semibold text-background"
      }
    >
      <span aria-hidden>{asteaptaAccept}</span>
      {fel === "lista" && <span className="sr-only">{text}</span>}
    </span>
  );
}
