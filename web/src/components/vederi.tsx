import Link from "next/link";
import { ButonDemo } from "@/components/demo";
import { cn } from "@/lib/utils";

const VEDERI = [
  { href: "/live", nume: "Urmărire" },
  { href: "/admin", nume: "Admin" },
  { href: "/user", nume: "Angajat" },
  { href: "/business", nume: "Business" },
];

/** Numele și semnul produsului, la fel în antetul fiecărei vederi. */
export function Marca() {
  return (
    <h1 className="flex items-center gap-2.5 font-heading text-lg">
      <i aria-hidden className="grid size-7 shrink-0 place-items-center rounded-[10px] bg-linear-135 from-primary via-(--ff-glow) via-55% to-promenada text-sm font-bold text-primary-foreground not-italic shadow-[0_4px_18px_rgb(255_160_209/0.3)]">F</i>
      FestFlow
    </h1>
  );
}

/** Paginile sunt vederi ale aceleiași seri, deci au același antet și se schimbă dintr-un loc. */
export function Vederi({ aici }: { aici: string }) {
  return (
    <>
    <nav aria-label="Vederi" className="flex max-w-full items-center overflow-x-auto rounded-full border bg-card p-1 text-sm">
      {VEDERI.map((v) => (
        <Link
          key={v.href}
          href={v.href}
          aria-current={v.href === aici ? "page" : undefined}
          className={cn(
            "flex min-h-9 shrink-0 items-center rounded-full px-2 font-medium lg:min-h-7 outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring sm:px-4",
            v.href === aici ? "bg-foreground text-background" : "text-muted-foreground hover:text-foreground",
          )}
        >
          {v.nume}
        </Link>
      ))}
      {/* Camera de control a simulatorului: altă aplicație, servită prin panou, deci o legătură obișnuită. */}
      <a
        href="/simulare"
        className="flex min-h-9 shrink-0 items-center rounded-full px-2 font-medium text-muted-foreground outline-none hover:text-foreground focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring sm:px-4 lg:min-h-7"
      >
        Simulare
      </a>
    </nav>
    {/* Turul demo se pornește din orice vedere; bara lui stă în layout, deci merge mai departe la schimbarea paginii. */}
    <ButonDemo />
    </>
  );
}
