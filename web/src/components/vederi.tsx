import Link from "next/link";
import { cn } from "@/lib/utils";

const VEDERI = [
  { href: "/live", nume: "Urmărire" },
  { href: "/admin", nume: "Admin" },
  { href: "/user", nume: "Angajat" },
];

/** Cele trei pagini sunt vederi ale aceleiași hărți, deci au același antet și se schimbă dintr-un loc. */
export function Vederi({ aici }: { aici: string }) {
  return (
    <nav aria-label="Vederi ale hărții" className="flex items-center rounded-full border bg-card p-1 text-sm">
      {VEDERI.map((v) => (
        <Link
          key={v.href}
          href={v.href}
          aria-current={v.href === aici ? "page" : undefined}
          className={cn(
            "flex min-h-9 items-center rounded-full px-3 font-medium outline-none focus-visible:ring-2 focus-visible:ring-ring sm:px-4",
            v.href === aici ? "bg-foreground text-background" : "text-muted-foreground hover:text-foreground",
          )}
        >
          {v.nume}
        </Link>
      ))}
    </nav>
  );
}
