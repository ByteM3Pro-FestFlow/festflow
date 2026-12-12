import Link from "next/link";
import { ArrowRight } from "lucide-react";

const ROLURI = [
  { href: "/admin", nume: "Admin", ce: "Vezi unde lipsesc oameni, întrebi echipa și confirmi mutările." },
  { href: "/user", nume: "Angajat", ce: "Vezi situația și răspunzi dacă poți merge unde e nevoie." },
  { href: "/live", nume: "Harta live", ce: "Vezi câți oameni sunt în fiecare zonă și cum vin, direct din API." },
];

export default function Page() {
  return (
    <main className="mx-auto flex min-h-svh max-w-xl flex-col justify-center gap-6 p-4">
      <div>
        <h1 className="text-3xl font-semibold tracking-tight">FestFlow</h1>
        <p className="mt-1 text-base text-muted-foreground">Cum intri în panou?</p>
      </div>
      <nav aria-label="Alege rolul" className="flex flex-col gap-3">
        {ROLURI.map((r) => (
          <Link
            key={r.href}
            href={r.href}
            className="flex items-center gap-4 rounded-xl bg-card p-5 outline-none ring-1 ring-border transition-colors hover:bg-muted focus-visible:ring-2 focus-visible:ring-ring"
          >
            <span className="flex-1">
              <span className="block text-lg font-medium">{r.nume}</span>
              <span className="block text-sm text-muted-foreground">{r.ce}</span>
            </span>
            <ArrowRight aria-hidden className="size-5 text-primary" />
          </Link>
        ))}
      </nav>
      <p className="text-sm text-muted-foreground">Demo cu date simulate, fără parolă.</p>
    </main>
  );
}
