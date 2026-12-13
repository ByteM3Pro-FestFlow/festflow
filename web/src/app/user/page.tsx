import { Suspense } from "react";
import type { Metadata, Viewport } from "next";
import { connection } from "next/server";
import { AplicatieStaff } from "@/components/staff/aplicatie";
import { agentPornit } from "@/lib/agent/flag";

export const metadata: Metadata = {
  title: "Angajat | FestFlow",
  // Adăugată pe ecranul principal al unui telefon sau al unei tablete, se deschide fără bara browserului.
  appleWebApp: { capable: true, title: "FestFlow", statusBarStyle: "black-translucent" },
};

// Conținutul ajunge sub decupajul ecranului; barele de sus și de jos țin cont de marginile sigure.
export const viewport: Viewport = { viewportFit: "cover" };

// AGENT_UI se citește la fiecare cerere, ca la `/admin`: cu el pornit, echipa angajatului vine din tabloul
// operațional al serverului. Angajatul nu are secțiunea „Agent”.
async function Angajat() {
  await connection();
  return <AplicatieStaff rol="user" agent={agentPornit()} />;
}

export default function Page() {
  return (
    <Suspense>
      <Angajat />
    </Suspense>
  );
}
