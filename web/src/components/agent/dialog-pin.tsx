"use client";

// Fereastra care cere PIN-ul operatorului când o scriere spre agent primește 401 `pin` (`lib/agent/pin.ts`). Câmpul și
// butoanele au aspectul cererii de PIN din bara turului demo. Fereastra este modală (`<dialog>` cu `showModal`): focusul
// rămâne în ea, pagina din spate e inertă, iar Escape renunță o singură dată, fără să ajungă la inspector.
import { useEffect, useId, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { inregistreazaIntrebarea } from "@/lib/agent/pin";
import { cn } from "@/lib/utils";

const BUTON = "min-h-11 gap-2 px-4 lg:min-h-9";
const CAMP =
  "h-11 w-full rounded-md border border-foreground/15 bg-background px-3 outline-none focus-visible:ring-2 focus-visible:ring-ring lg:h-9";

export const PIN_TEXTE = {
  titlu: "PIN-ul operatorului",
  text: "Comenzile către agent cer PIN-ul operatorului. Citirea rămâne deschisă oricui.",
  gresit: "PIN greșit.",
  continua: "Continuă",
  renunta: "Renunță",
};

export function DialogPin() {
  const fereastra = useRef<HTMLDialogElement>(null);
  const camp = useRef<HTMLInputElement>(null);
  const idTitlu = useId();
  const idText = useId();
  const [pin, setPin] = useState("");
  const [gresit, setGresit] = useState(false);
  // Cât comanda pleacă din nou cu PIN-ul dat, butoanele așteaptă răspunsul.
  const [asteapta, setAsteapta] = useState(false);
  const raspunde = useRef<((pin: string | null) => void) | null>(null);
  // Controlul care a pornit comanda: focusul se întoarce pe el.
  const inapoi = useRef<HTMLElement | null>(null);

  useEffect(
    () =>
      inregistreazaIntrebarea({
        cere(eGresit) {
          return new Promise((gata) => {
            raspunde.current = gata;
            setGresit(eGresit);
            setAsteapta(false);
            const d = fereastra.current;
            if (d && !d.open) {
              const activ = document.activeElement;
              inapoi.current = activ instanceof HTMLElement && activ !== document.body ? activ : null;
              setPin("");
              d.showModal();
            }
            // Sincron: fereastra ia focusul de la cine îl avea, fără un cadru în care să stea pe <body>.
            camp.current?.focus();
            camp.current?.select();
          });
        },
        gata() {
          raspunde.current = null;
          setAsteapta(false);
          setGresit(false);
          setPin("");
          if (fereastra.current?.open) fereastra.current.close();
          const tinta = inapoi.current;
          inapoi.current = null;
          // Focusul revine unde era la deschidere: pe ținta cardului la o decizie, pe control la mod și la reguli; după
          // „Renunță”, butonul unei decizii îl ia înapoi, dacă mai există.
          if (tinta?.isConnected) tinta.focus();
        },
      }),
    [],
  );

  const trimite = (valoare: string | null) => {
    const f = raspunde.current;
    if (!f) return;
    raspunde.current = null;
    if (valoare !== null) {
      // „Continuă” rămâne în pagină și focalizabil (doar `aria-disabled`); focusul trece totuși pe câmp, unde îl vrea
      // următorul PIN, dacă acesta e greșit.
      camp.current?.focus();
      setAsteapta(true);
    }
    f(valoare);
  };

  return (
    <dialog
      ref={fereastra}
      aria-labelledby={idTitlu}
      aria-describedby={idText}
      // Escape: o singură dată, aici. `cancel` al browserului nu mai face nimic în plus.
      onCancel={(e) => e.preventDefault()}
      onKeyDown={(e) => {
        if (e.key !== "Escape") return;
        e.preventDefault();
        e.stopPropagation();
        trimite(null);
      }}
      className="m-auto w-[calc(100%-2rem)] max-w-sm rounded-xl bg-card p-4 text-card-foreground ring-1 ring-foreground/15 backdrop:bg-background/80"
    >
      <form
        className="flex flex-col gap-3"
        onSubmit={(e) => {
          e.preventDefault();
          if (pin !== "" && !asteapta) trimite(pin);
        }}
      >
        <h2 id={idTitlu} className="font-heading text-lg">
          {PIN_TEXTE.titlu}
        </h2>
        <p id={idText} className="text-sm text-muted-foreground">
          {PIN_TEXTE.text}
        </p>
        <input
          ref={camp}
          type="password"
          autoComplete="off"
          autoCapitalize="none"
          spellCheck={false}
          aria-label="PIN"
          aria-invalid={gresit}
          required
          value={pin}
          onChange={(e) => setPin(e.target.value)}
          className={CAMP}
        />
        {gresit && (
          <p role="alert" className="text-sm text-destructive">
            {PIN_TEXTE.gresit}
          </p>
        )}
        <div className="flex flex-wrap justify-end gap-2">
          <Button type="button" variant="ghost" size="lg" className={BUTON} onClick={() => trimite(null)}>
            {PIN_TEXTE.renunta}
          </Button>
          <Button type="submit" size="lg" className={cn(BUTON, "aria-disabled:opacity-50")} aria-disabled={asteapta || undefined}>
            {PIN_TEXTE.continua}
          </Button>
        </div>
      </form>
    </dialog>
  );
}
