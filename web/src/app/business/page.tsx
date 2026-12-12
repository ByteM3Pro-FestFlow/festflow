import type { Metadata } from "next";
import { PaginaBusiness } from "@/components/business/pagina-business";

export const metadata: Metadata = { title: "Business | FestFlow" };

export default function Page() {
  return <PaginaBusiness />;
}
