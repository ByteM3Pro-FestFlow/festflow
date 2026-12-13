"use client";

// Butonul „Demo” din antet și bara turului, de jos. Pașii sunt în lib/demo.ts, iar cel care îi rulează în lib/demo-tur.ts.
import { useEffect, useRef, useState } from "react";
import { Pause, Play, SkipForward, Square } from "lucide-react";
import { Button } from "@/components/ui/button";
import { PASI, VITEZA_CALMA } from "@/lib/demo";
import { comenziTur, useTur } from "@/lib/demo-tur";
import { cn } from "@/lib/utils";

/** Pornește turul. Cât turul rulează, un al doilea clic nu face nimic. */
export function ButonDemo() {
  const { faza } = useTur();
  const ruleaza = faza === "merge" || faza === "pauza";
  return (
    <Button
      variant="outline"
      size="lg"
      aria-pressed={ruleaza}
      title={ruleaza ? "Turul demo rulează; îl conduci din bara de jos" : "Rulează singur un tur al serii, cât vorbești"}
      onClick={comenziTur.cere}
      className="min-h-11 gap-2 px-4 lg:min-h-9"
    >
      {ruleaza ? <i aria-hidden className="size-2 rounded-full bg-primary motion-safe:animate-pulse" /> : <Play aria-hidden />}
      Demo
    </Button>
  );
}

const BUTON = "min-h-11 gap-2 px-4 lg:min-h-9";

/** Bara turului, aceeași pe toate paginile: pasul curent, cât a trecut din el și cele trei comenzi. */
export function BaraDemo() {
  const tur = useTur();
  const [inaltime, setInaltime] = useState(0);
  const [pin, setPin] = useState("");
  const bara = useRef<HTMLDivElement>(null);
  const vizibila = tur.faza !== "oprit";

  // Bara e fixă, deci pagina primește dedesubt exact înălțimea ei: nimic din pagină nu rămâne acoperit la capăt.
  useEffect(() => {
    const el = bara.current;
    if (!el) return;
    const masoara = new ResizeObserver(() => setInaltime(el.offsetHeight));
    masoara.observe(el);
    return () => masoara.disconnect();
  }, [vizibila]);

  if (!vizibila) return null;
  const pas = PASI[Math.min(tur.pas, PASI.length - 1)];
  const titlu =
    tur.faza === "confirmare"
      ? "Turul demo repornește seara de la 17:00 pentru toți cei care o urmăresc."
      : tur.faza === "gata"
        ? tur.eroare ? "Turul demo s-a oprit." : `Turul s-a încheiat. Seara merge mai departe, la ${VITEZA_CALMA}×.`
        : pas.titlu;

  return (
    <>
      <div aria-hidden style={{ height: inaltime }} />
      <section
        ref={bara}
        aria-label="Turul demo"
        className="fixed inset-x-0 bottom-0 z-40 border-t border-foreground/15 bg-card/92 shadow-[0_-12px_32px] shadow-background/32 backdrop-blur-[18px]"
      >
        <div aria-hidden className="h-0.5 bg-foreground/8">
          <div
            className={cn("h-full bg-primary motion-safe:transition-[width] motion-safe:duration-300 motion-safe:ease-linear", tur.faza === "pauza" && "bg-muted-foreground")}
            style={{ width: `${(tur.faza === "confirmare" ? 0 : tur.progres) * 100}%` }}
          />
        </div>
        <div className="mx-auto flex max-w-[1600px] flex-col gap-x-6 gap-y-3 px-4 py-3 lg:flex-row lg:items-center lg:px-6">
          <div className="flex min-w-0 flex-1 flex-col gap-1">
            <p className="flex flex-wrap items-center gap-x-3 font-mono text-xs text-muted-foreground">
              <span>
                {tur.faza === "confirmare" ? `Demo · ${PASI.length} pași, cam două minute` : `Demo · pasul ${Math.min(tur.pas + 1, PASI.length)} din ${PASI.length}`}
              </span>
              {tur.faza === "pauza" && <span className="text-foreground">în pauză</span>}
              {tur.ceas && tur.faza !== "confirmare" && tur.faza !== "gata" && <span>ora serii {tur.ceas}</span>}
              <span>date simulate</span>
            </p>
            <p aria-live="polite" className="font-heading text-lg text-balance lg:text-2xl">
              {titlu}
            </p>
            {tur.eroare && (
              <p role="alert" className="text-sm text-destructive">
                {tur.eroare}
              </p>
            )}
          </div>
          {tur.cerePin ? (
            <form
              className="flex items-end gap-2"
              onSubmit={(e) => {
                e.preventDefault();
                comenziTur.punePin(pin);
                setPin("");
              }}
            >
              <label className="flex flex-1 flex-col gap-1 text-sm">
                PIN-ul operatorului
                <input
                  type="password"
                  autoComplete="off"
                  autoCapitalize="none"
                  spellCheck={false}
                  required
                  value={pin}
                  onChange={(e) => setPin(e.target.value)}
                  className="h-11 w-full min-w-28 rounded-md border border-foreground/15 bg-background px-3 outline-none focus-visible:ring-2 focus-visible:ring-ring lg:h-9 lg:w-36"
                />
              </label>
              <Button type="submit" size="lg" className={BUTON}>
                Continuă
              </Button>
              <Button variant="ghost" size="lg" className={BUTON} onClick={comenziTur.opreste}>
                Oprește
              </Button>
            </form>
          ) : (
            <div className="flex flex-wrap items-center gap-2">
              {tur.faza === "confirmare" && (
                <>
                  <Button size="lg" className={BUTON} onClick={comenziTur.porneste}>
                    <Play aria-hidden /> Pornește turul
                  </Button>
                  <Button variant="ghost" size="lg" className={BUTON} onClick={comenziTur.opreste}>
                    Renunță
                  </Button>
                </>
              )}
              {(tur.faza === "merge" || tur.faza === "pauza") && (
                <>
                  {tur.faza === "merge" ? (
                    <Button variant="outline" size="lg" className={BUTON} onClick={comenziTur.pauza}>
                      <Pause aria-hidden /> Pauză
                    </Button>
                  ) : (
                    <Button size="lg" className={BUTON} onClick={comenziTur.continua}>
                      <Play aria-hidden /> Continuă
                    </Button>
                  )}
                  <Button variant="outline" size="lg" className={BUTON} onClick={comenziTur.urmatorul}>
                    <SkipForward aria-hidden /> Pasul următor
                  </Button>
                  <Button variant="ghost" size="lg" className={BUTON} onClick={comenziTur.opreste}>
                    <Square aria-hidden /> Oprește
                  </Button>
                </>
              )}
              {tur.faza === "gata" && (
                <Button variant="outline" size="lg" className={BUTON} onClick={comenziTur.inchide}>
                  Închide
                </Button>
              )}
            </div>
          )}
        </div>
      </section>
    </>
  );
}
