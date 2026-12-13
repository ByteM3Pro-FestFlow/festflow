import Link from "next/link";
import { ArrowRight } from "lucide-react";

const ROLURI = [
  { href: "/simulare", nume: "Simulare", ce: "Harta cu toți oamenii și toate cifrele serii. Cu PIN-ul operatorului, o conduci de aici." },
  { href: "/admin", nume: "Admin", ce: "Vezi unde lipsesc oameni, întrebi echipa și confirmi mutările." },
  { href: "/user", nume: "Angajat", ce: "Vezi situația și răspunzi dacă poți merge unde e nevoie." },
  { href: "/live", nume: "Urmărire", ce: "Aceeași hartă, de unde muți telefoanele echipei și conduci simularea." },
];

export default function Page() {
  return (
    <main className="mx-auto flex min-h-svh max-w-xl flex-col justify-center gap-6 p-4">
      <div>
        <h1 className="flex items-center gap-3 font-heading text-4xl">
          <i aria-hidden className="grid size-11 shrink-0 place-items-center rounded-lg bg-linear-135 from-primary via-(--ff-glow) via-55% to-promenada text-xl font-bold text-primary-foreground not-italic shadow-[0_4px_18px] shadow-primary/30">F</i>
          FestFlow
        </h1>
        <p className="mt-3 text-base text-muted-foreground">
          Agentul de operațiuni al festivalului: vede din cifre unde se va forma coada și propune ce e de făcut; omul acceptă
          dintr-o apăsare.
        </p>
        <p className="mt-2 text-base text-muted-foreground">Cum intri în panou?</p>
      </div>
      <nav aria-label="Alege rolul" className="flex flex-col gap-3">
        {ROLURI.map((r) => {
          // Camera de control este altă aplicație, servită prin panou: o legătură obișnuită, nu o rută.
          const Legatura = r.href === "/simulare" ? "a" : Link;
          return (
          <Legatura
            key={r.href}
            href={r.href}
            className="lumina flex items-center gap-4 rounded-xl bg-card/80 p-5 inset-shadow-[0_1px_0] inset-shadow-foreground/6.5 shadow-[0_10px_34px] shadow-background/34 ring-1 ring-foreground/8 transition outline-none hover:-translate-y-px hover:ring-foreground/20 focus-visible:ring-2 focus-visible:ring-ring"
          >
            <span className="flex-1">
              <span className="block font-heading text-lg">{r.nume}</span>
              <span className="block text-sm text-muted-foreground">{r.ce}</span>
            </span>
            <ArrowRight aria-hidden className="size-5 text-primary" />
          </Legatura>
          );
        })}
      </nav>
      <p className="text-sm text-muted-foreground">Demo cu date simulate, fără parolă.</p>
    </main>
  );
}
