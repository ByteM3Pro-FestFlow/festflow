"use client";

import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { FlaskConical, MessageCircle } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { tintaFocus } from "@/lib/agent/flux";
import { TEXT_FARA_PIN } from "@/lib/agent/mod";
import { useAgent } from "@/lib/agent/use-agent";
import { chat } from "@/lib/agent/use-chat";
import { ChatAgent, ID_CHAT } from "./chat";
import { ID_FILTRU, type LaLoc, idCard } from "./decizie-piese";
import { FluxDecizii } from "./flux";
import { Inspector } from "./inspector";
import { ModAgent } from "./mod";
import { DialogPin } from "./dialog-pin";
import { CarduriPorti } from "./porti";
import { ReguliPermanente } from "./reguli";
import { BandaScor } from "./scor";

/**
 * Secțiunea „Agent”: de aici omul supraveghează agentul de operațiuni.
 *
 * Pe un ecran lat (lg), fiecare pe toată lățimea: bara modului (un rând subțire), banda scorului, porțile, apoi fluxul
 * deciziilor cu o coloană în dreapta, care arată inspectorul deciziei alese sau, fără nicio decizie aleasă, regulile
 * permanente. Bara modului rămâne lipită sub bara de instrumente, deci modul se vede la orice derulare, iar coloana din
 * dreapta se lipește sub ea.
 *
 * Pe un ecran îngust, o coloană: modul, porțile, fluxul, coloana din dreapta, scorul. Ordinea din pagină este cea
 * îngustă, ca tastatura să treacă prin carduri în ordinea în care se citesc.
 */
export function PaginaAgent({
  decizieAleasa: aleasaDinAfara,
  onDecizieAleasa,
  onLoc,
}: {
  /** Decizia aleasă, ținută de aplicație ca să rămână aleasă după un drum pe hartă; fără `onDecizieAleasa`, pagina o ține singură. */
  decizieAleasa?: string | null;
  onDecizieAleasa?: (id: string | null) => void;
  /** Arată locul unei decizii pe harta panoului; fără el, nu se oferă „Arată pe hartă”. */
  onLoc?: LaLoc;
} = {}) {
  const { tablou, comenzi } = useAgent();
  const [aleasaAici, setAleasaAici] = useState<string | null>(null);
  const decizieAleasa = onDecizieAleasa ? (aleasaDinAfara ?? null) : aleasaAici;
  const setDecizieAleasa = onDecizieAleasa ?? setAleasaAici;
  const decizie = tablou.decizii.find((d) => d.id === decizieAleasa) ?? null;

  // Chatul și inspectorul nu se văd deodată: o decizie aleasă închide chatul, chatul deschis închide inspectorul.
  // Conversația rămâne în `use-chat.ts`.
  const [chatDeschis, setChatDeschis] = useState(false);
  const butonChat = useRef<HTMLButtonElement>(null);
  const alege = (id: string | null) => {
    setDecizieAleasa(id);
    if (id !== null) setChatDeschis(false);
  };
  /** O decizie citată în chat: focusul pe cardul ei din flux (sau pe filtru, dacă filtrul l-a ascuns). */
  const laDecizieCitata = (id: string) =>
    requestAnimationFrame(() => {
      const tinta = tintaFocus([idCard(id), ID_FILTRU], (x) => document.getElementById(x) !== null);
      if (tinta) document.getElementById(tinta)?.focus();
    });

  // Omul părăsește pagina (altă adresă, nu altă secțiune): ce e în zbor în chat se oprește, conversația se uită.
  // Next.js poate păstra pagina ascunsă (cu starea ei) și o arată din nou la „Înapoi”: sertarul revine închis.
  useEffect(
    () => () => {
      setTimeout(() => {
        if (window.location.pathname.startsWith("/admin")) return;
        chat.paraseste();
        setChatDeschis(false);
      }, 0);
    },
    [],
  );

  // Înălțimea barei modului (crește cu pauza, confirmarea sau o eroare): coloana din dreapta se lipește sub ea.
  const pagina = useRef<HTMLDivElement>(null);
  const bara = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const p = pagina.current;
    const b = bara.current;
    if (!p || !b) return;
    const masoara = () => p.style.setProperty("--bara-mod", `${b.getBoundingClientRect().height}px`);
    masoara();
    const o = new ResizeObserver(masoara);
    o.observe(b);
    return () => o.disconnect();
  }, []);

  return (
    // `--bara-sus` urmează înălțimea barei de instrumente din `staff/aplicatie.tsx` (min-h-13 și linia de jos).
    <div
      ref={pagina}
      // `wrap-anywhere`: textele serverului (motive, titluri, reguli, refuzuri) se rup oriunde, ca un cuvânt lung să nu
      // lărgească pagina; se moștenește în toată secțiunea.
      className="flex flex-col gap-4 wrap-anywhere [--bara-sus:calc(3.25rem+1px)] lg:grid lg:grid-cols-[minmax(0,1fr)_24rem] lg:items-start lg:gap-3"
    >
      {tablou.simulat && (
        <p className="flex items-center gap-1.5 text-xs font-medium lg:col-span-2 lg:row-start-1">
          <FlaskConical aria-hidden className="size-3.5" />
          Date simulate
          <span className="font-normal text-muted-foreground">· seara la {tablou.oraSerii}</span>
        </p>
      )}
      {/* Lipită sub bara de instrumente; fundalul și cei 0,75rem de sus și de jos (cât golul grilei) acoperă ce trece pe dedesubt. */}
      <div
        ref={bara}
        className="min-w-0 lg:sticky lg:top-(--bara-sus) lg:z-20 lg:col-span-2 lg:row-start-2 lg:-my-3 lg:bg-background lg:py-3"
      >
        <ModAgent
          mod={tablou.mod}
          stare={tablou.stare}
          onMod={comenzi.schimbaModul}
          inZbor={tablou.modInZbor}
          langaComutator={
            <Button
              ref={butonChat}
              variant="secondary"
              aria-expanded={chatDeschis}
              aria-controls={ID_CHAT}
              className="h-10 shrink-0 motion-reduce:transition-none motion-reduce:active:scale-100 sm:h-8"
              onClick={() => {
                if (chatDeschis) {
                  setChatDeschis(false);
                  return;
                }
                setDecizieAleasa(null);
                setChatDeschis(true);
              }}
            >
              <MessageCircle aria-hidden />
              Întreabă agentul
            </Button>
          }
        />
        {/* Doar când serverul panoului spune că nu are PIN; până la prima citire nu se știe și nu apare. */}
        {tablou.cerePin === false && <p className="mt-1.5 px-1 text-xs text-muted-foreground">{TEXT_FARA_PIN}</p>}
      </div>
      {tablou.stare.fel === "necitit" ? (
        // Până la prima citire nu se arată nimic ca zero sau ca „nicio poartă”.
        <Card size="sm" role="status" className="px-3.5 py-2.5 lg:col-span-2 lg:row-start-3">
          <p className="text-sm text-muted-foreground">Se citesc datele agentului…</p>
        </Card>
      ) : (
        <>
          <div className="min-w-0 lg:col-span-2 lg:row-start-4">
            <CarduriPorti porti={tablou.porti} oraSerii={tablou.oraSerii} faraDate={tablou.faraDate.porti} />
          </div>
          <div className="min-w-0 lg:col-start-1 lg:row-start-5">
            <FluxDecizii
              decizii={tablou.decizii}
              aleasa={decizieAleasa}
              onAlege={alege}
              comenzi={comenzi}
              ceas={tablou.ceas}
              faraDate={tablou.faraDate.decizii}
              taiate={tablou.deciziiTaiate}
              necitite={tablou.necitite.length}
              onLoc={onLoc}
            />
          </div>
          {/* Lipită sub bara modului; mai lungă decât ecranul, se derulează în interior. */}
          <div className="min-w-0 lg:sticky lg:top-[calc(var(--bara-sus)+var(--bara-mod,5rem))] lg:col-start-2 lg:row-start-5 lg:-m-px lg:max-h-[calc(100svh-var(--bara-sus)-var(--bara-mod,5rem)-1rem)] lg:overflow-y-auto lg:p-px">
            {decizie ? (
              <Inspector decizie={decizie} comenzi={comenzi} ceas={tablou.ceas} onInchide={() => setDecizieAleasa(null)} onLoc={onLoc} />
            ) : (
              <ReguliPermanente reguli={tablou.reguli} onSterge={comenzi.stergeRegula} faraDate={tablou.faraDate.reguli} inZbor={tablou.reguliInZbor} />
            )}
          </div>
          <div className="min-w-0 lg:col-span-2 lg:row-start-3">
            <BandaScor scor={tablou.scor} faraDate={tablou.faraDate.scor} />
          </div>
        </>
      )}
      <ChatAgent
        deschis={chatDeschis}
        onInchide={() => setChatDeschis(false)}
        buton={butonChat}
        decizii={tablou.decizii}
        agentIndisponibil={tablou.stare.fel === "indisponibil" || tablou.stare.fel === "oprit" || tablou.mod === "oprit"}
        onDecizie={laDecizieCitata}
      />
      {/*
        Fereastra PIN-ului operatorului, pentru scrierile spre agent și întrebările din chat; se deschide doar când
        serverul cere PIN. Stă direct în <body>, lângă sertarul de chat, ca pagina făcută inertă de sertar sub 1024 px
        să nu o facă și pe ea inertă.
      */}
      {createPortal(
        <div className="hig" data-sare-inert="">
          <DialogPin />
        </div>,
        document.body,
      )}
    </div>
  );
}
