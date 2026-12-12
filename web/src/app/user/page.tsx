import type { Metadata, Viewport } from "next";
import { AplicatieAngajat } from "@/components/angajat/aplicatie";

export const metadata: Metadata = {
  title: "Angajat | FestFlow",
  // Adăugată pe ecranul principal al telefonului, se deschide ca o aplicație, fără bara browserului.
  appleWebApp: { capable: true, title: "FestFlow", statusBarStyle: "black-translucent" },
};

// Conținutul ajunge sub decupajul ecranului; barele de sus și de jos țin cont de marginile sigure.
export const viewport: Viewport = { viewportFit: "cover" };

export default function Page() {
  return <AplicatieAngajat />;
}
