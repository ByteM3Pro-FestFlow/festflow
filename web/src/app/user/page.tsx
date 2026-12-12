import type { Metadata, Viewport } from "next";
import { AplicatieStaff } from "@/components/staff/aplicatie";

export const metadata: Metadata = {
  title: "Angajat | FestFlow",
  // Adăugată pe ecranul principal al unui telefon sau al unei tablete, se deschide fără bara browserului.
  appleWebApp: { capable: true, title: "FestFlow", statusBarStyle: "black-translucent" },
};

// Conținutul ajunge sub decupajul ecranului; barele de sus și de jos țin cont de marginile sigure.
export const viewport: Viewport = { viewportFit: "cover" };

export default function Page() {
  return <AplicatieStaff rol="user" />;
}
