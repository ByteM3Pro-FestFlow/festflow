import type { Metadata } from "next";
import { PaginaLive } from "@/components/live/pagina-live";

export const metadata: Metadata = { title: "Live | FestFlow" };

export default function Page() {
  return <PaginaLive />;
}
