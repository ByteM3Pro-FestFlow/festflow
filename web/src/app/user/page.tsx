import type { Metadata } from "next";
import { Panou } from "@/components/panou/panou";

export const metadata: Metadata = { title: "Angajat | FestFlow" };

export default function Page() {
  return <Panou rol="user" />;
}
