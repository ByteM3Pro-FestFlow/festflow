import type { Metadata } from "next";
import { Panou } from "@/components/panou/panou";

export const metadata: Metadata = { title: "Admin | FestFlow" };

export default function Page() {
  return <Panou rol="admin" />;
}
