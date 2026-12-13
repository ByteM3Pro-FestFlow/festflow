"use client";

import { type RefObject, useEffect, useEffectEvent, useLayoutEffect, useRef, useState, useSyncExternalStore } from "react";
import { createPortal } from "react-dom";
import { X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { LIMITA_TEXT, laLimita, poateReincerca, textNumarator } from "@/lib/agent/chat";
import type { Decizie } from "@/lib/agent/tipuri";
import { chat, useChat } from "@/lib/agent/use-chat";
import { cn } from "@/lib/utils";
import { SchimbChat } from "./chat-mesaj";

export const ID_CHAT = "chat-agent";
const ID_TITLU = "chat-agent-titlu";

const SUGESTII = ["De ce ai luat ultima decizie?", "Unde lipsesc oameni acum?", "Ce s-a schimbat în ultima jumătate de oră?"];
/** Lista urmărește capătul doar dacă cititorul era la cel mult atâția pixeli de el. */
const LANGA_CAPAT_PX = 40;
const RANDURI_MAX = 6;
const FARA_MISCARE = "motion-reduce:transition-none motion-reduce:active:scale-100";

// De la această lățime sertarul acoperă partea din dreapta a paginii, ca inspectorul, iar pagina rămâne folosibilă;
// mai jos o acoperă toată, ca o foaie, iar pagina din spate e inertă.
const LAT = "(min-width: 64rem)";
const useLat = () =>
  useSyncExternalStore(
    (f) => {
      const m = matchMedia(LAT);
      m.addEventListener("change", f);
      return () => m.removeEventListener("change", f);
    },
    () => matchMedia(LAT).matches,
    () => true,
  );

export type PropsChat = {
  deschis: boolean;
  /** `focus`: focusul se întoarce pe butonul care a deschis sertarul. */
  onInchide: (focus: boolean) => void;
  /** Butonul „Întreabă agentul”, unde se întoarce focusul la închidere. */
  buton: RefObject<HTMLButtonElement | null>;
  decizii: Decizie[];
  /** Pagina știe că agentul este oprit sau indisponibil; câmpul rămâne folosibil, serverul hotărăște. */
  agentIndisponibil: boolean;
  /** Clic pe o decizie citată: pagina mută focusul pe cardul ei din flux. */
  onDecizie: (id: string) => void;
};

/**
 * Sertarul „Întreabă agentul”: întrebări către agent, cu răspunsul sosit în flux. Agentul doar citește; o regulă
 * propusă se salvează doar la clicul omului. Sertarul rămâne în pagină și când e închis (ascuns), ca ciorna să rămână;
 * conversația stă în `use-chat.ts`, deci rămâne și când omul trece prin alte secțiuni.
 */
export function ChatAgent({ deschis, onInchide, buton, decizii, agentIndisponibil, onDecizie }: PropsChat) {
  const c = useChat();
  const lat = useLat();
  const [ciorna, setCiorna] = useState("");
  /** O lipire pe care `maxLength` a tăiat-o; anunțul rămâne până la următoarea editare. */
  const [scurtat, setScurtat] = useState(false);
  const dinLipire = useRef(false);
  const radacina = useRef<HTMLDivElement>(null);
  const camp = useRef<HTMLTextAreaElement>(null);
  const lista = useRef<HTMLDivElement>(null);
  const langaCapat = useRef(true);

  const inZbor = c.inZbor !== null;
  const plin = laLimita(c);
  const ultimul = c.schimburi.at(-1);
  const numarator = textNumarator(ciorna.length);

  const inchide = () => {
    onInchide(true);
    requestAnimationFrame(() => buton.current?.focus());
  };

  // Deschis: focusul pe câmpul întrebării.
  useEffect(() => {
    if (deschis) requestAnimationFrame(() => camp.current?.focus());
  }, [deschis]);

  // Omul a renunțat la PIN: întrebarea nu a plecat, deci se întoarce în câmp, cu focusul pe el.
  // Textul se pune la randare (o singură dată pentru fiecare renunțare), focusul după.
  const nrInapoi = c.inapoi?.nr ?? 0;
  const [inapoiPus, setInapoiPus] = useState(nrInapoi);
  if (inapoiPus !== nrInapoi) {
    setInapoiPus(nrInapoi);
    if (c.inapoi) {
      setCiorna(c.inapoi.text);
      setScurtat(false);
    }
  }
  useEffect(() => {
    if (nrInapoi > 0) camp.current?.focus();
  }, [nrInapoi]);

  /**
   * Focusul pe câmpul întrebării, înainte ca butonul apăsat să dispară sau să devină inactiv (o sugestie, „Trimite”,
   * „Oprește”, „Încearcă din nou”, „Conversație nouă”); rămâne acolo și după răspuns.
   */
  const peCamp = () => camp.current?.focus();

  // Escape închide sertarul, o singură dată; o întrebare deschisă în pagină (modul Autonom) își ia singură tasta.
  const laTasta = useEffectEvent((e: KeyboardEvent) => {
    if (e.key !== "Escape" || e.defaultPrevented || e.isComposing) return;
    e.preventDefault();
    e.stopPropagation();
    inchide();
  });
  useEffect(() => {
    if (!deschis) return;
    const f = (e: KeyboardEvent) => laTasta(e);
    document.addEventListener("keydown", f);
    return () => document.removeEventListener("keydown", f);
  }, [deschis]);

  // Sub 1024 px sertarul acoperă pagina: tot ce e în afara lui devine inert.
  useEffect(() => {
    if (!deschis || lat) return;
    const eu = radacina.current;
    const facute: Element[] = [];
    for (const el of Array.from(document.body.children)) {
      // Fereastra PIN-ului (`data-sare-inert`) se poate deschide peste sertar, deci rămâne vie.
      if (el === eu || el.hasAttribute("inert") || el.hasAttribute("data-sare-inert")) continue;
      el.setAttribute("inert", "");
      facute.push(el);
    }
    return () => facute.forEach((el) => el.removeAttribute("inert"));
  }, [deschis, lat]);

  // Câmpul crește cu textul, de la 2 la 6 rânduri.
  useLayoutEffect(() => {
    const t = camp.current;
    if (!t) return;
    t.style.height = "auto";
    const stil = getComputedStyle(t);
    const rand = parseFloat(stil.lineHeight) || 20;
    const margini = parseFloat(stil.paddingTop) + parseFloat(stil.paddingBottom) + parseFloat(stil.borderTopWidth) + parseFloat(stil.borderBottomWidth);
    t.style.height = `${Math.min(t.scrollHeight + parseFloat(stil.borderTopWidth) + parseFloat(stil.borderBottomWidth), rand * RANDURI_MAX + margini)}px`;
  }, [ciorna, deschis]);

  // Cât un răspuns sosește, lista îl urmează doar dacă cititorul era jos.
  useLayoutEffect(() => {
    const l = lista.current;
    if (l && langaCapat.current) l.scrollTop = l.scrollHeight;
  }, [c]);

  function trimite(text: string) {
    if (!chat.trimite(text)) return false;
    langaCapat.current = true;
    return true;
  }

  function trimiteCiorna() {
    if (!trimite(ciorna)) return;
    setCiorna("");
    setScurtat(false);
  }

  function conversatieNoua() {
    peCamp();
    chat.noua();
  }

  function laDecizie(id: string) {
    if (!lat) onInchide(false);
    onDecizie(id);
  }

  // Tab rămâne în foaie sub 1024 px.
  function capcana(e: React.KeyboardEvent) {
    if (e.key !== "Tab" || lat || !radacina.current) return;
    const toate = Array.from(radacina.current.querySelectorAll<HTMLElement>("button, textarea, [tabindex]:not([tabindex='-1'])")).filter(
      (x) => !x.hasAttribute("disabled") && x.offsetParent !== null,
    );
    if (toate.length === 0) return;
    const [primul, ultimulEl] = [toate[0], toate[toate.length - 1]];
    if (e.shiftKey && document.activeElement === primul) {
      e.preventDefault();
      ultimulEl.focus();
    } else if (!e.shiftKey && document.activeElement === ultimulEl) {
      e.preventDefault();
      primul.focus();
    }
  }

  return createPortal(
    <div
      ref={radacina}
      id={ID_CHAT}
      hidden={!deschis}
      role={lat ? "complementary" : "dialog"}
      aria-modal={lat ? undefined : true}
      aria-label="Întreabă agentul"
      onKeyDown={capcana}
      className={cn(
        "hig fixed inset-0 z-50 flex flex-col bg-background pt-[env(safe-area-inset-top)] pb-[env(safe-area-inset-bottom)] text-foreground",
        "lg:inset-auto lg:top-[calc(3.25rem+1px)] lg:right-0 lg:bottom-0 lg:z-40 lg:w-[26rem] lg:border-l lg:border-foreground/8 lg:pt-0 lg:pb-0",
      )}
    >
      <div className="flex flex-col gap-1 border-b border-foreground/8 px-4 py-3">
        <div className="flex items-center gap-2">
          <h2 id={ID_TITLU} className="mr-auto font-heading text-lg">
            Întreabă agentul
          </h2>
          {c.schimburi.length > 0 && (
            <Button variant="ghost" size="sm" className={FARA_MISCARE} onClick={conversatieNoua}>
              Conversație nouă
            </Button>
          )}
          <Button variant="ghost" size="icon-sm" aria-label="Închide" className={FARA_MISCARE} onClick={inchide}>
            <X />
          </Button>
        </div>
        <p className="text-xs text-muted-foreground">Agentul doar citește: cifrele din panou și deciziile lui. Din chat nu pleacă nicio comandă.</p>
      </div>

      <div
        ref={lista}
        onScroll={(e) => {
          const l = e.currentTarget;
          langaCapat.current = l.scrollHeight - l.scrollTop - l.clientHeight <= LANGA_CAPAT_PX;
        }}
        className="min-h-0 flex-1 overflow-y-auto overscroll-contain px-4 py-4"
      >
        {c.schimburi.length === 0 ? (
          <div className="flex flex-col gap-2">
            <ul aria-label="Întrebări sugerate" className="flex flex-col gap-2">
              {SUGESTII.map((s) => (
                <li key={s}>
                  <Button
                    variant="secondary"
                    className={cn(FARA_MISCARE, "h-auto min-h-9 w-full justify-start py-2 text-left whitespace-normal")}
                    onClick={() => {
                      peCamp();
                      trimite(s);
                    }}
                  >
                    {s}
                  </Button>
                </li>
              ))}
            </ul>
          </div>
        ) : (
          <ol aria-live="polite" aria-relevant="additions text" className="flex flex-col gap-6">
            {c.schimburi.map((s) => (
              <SchimbChat
                key={s.id}
                schimb={s}
                poateReincerca={s.id === ultimul?.id && poateReincerca(c, s.id)}
                onReincearca={() => {
                  peCamp();
                  langaCapat.current = true;
                  chat.reincearca();
                }}
                onSalveaza={() => void chat.salveazaRegula(s.id)}
                onRenunta={() => chat.renuntaRegula(s.id)}
                decizii={decizii}
                onDecizie={laDecizie}
              />
            ))}
          </ol>
        )}
      </div>

      <div className="flex flex-col gap-2 border-t border-foreground/8 px-4 pt-3 pb-3">
        {plin && (
          <div className="flex flex-wrap items-center gap-x-3 gap-y-2 rounded-md border border-border px-3 py-2">
            <p className="min-w-0 flex-1 basis-48 text-sm">Conversația a ajuns la limită. Începe una nouă.</p>
            <Button variant="secondary" className={FARA_MISCARE} onClick={conversatieNoua}>
              Conversație nouă
            </Button>
          </div>
        )}
        {agentIndisponibil && <p className="rounded-md border border-border px-3 py-2 text-sm text-muted-foreground">Agentul nu este disponibil acum.</p>}
        <form
          className="flex flex-col gap-1"
          onSubmit={(e) => {
            e.preventDefault();
            peCamp();
            if (inZbor) chat.opreste();
            else trimiteCiorna();
          }}
        >
          <div className="flex items-end gap-2">
            <textarea
              ref={camp}
              rows={2}
              value={ciorna}
              maxLength={LIMITA_TEXT}
              aria-label="Întrebarea ta"
              aria-describedby={[numarator && "chat-numarator", scurtat && "chat-scurtat"].filter(Boolean).join(" ") || undefined}
              placeholder="Scrie o întrebare"
              // Cât un răspuns e în zbor, câmpul nu primește text; rămâne focusabil, ca focusul să nu se piardă.
              readOnly={inZbor}
              aria-disabled={inZbor || undefined}
              onChange={(e) => {
                setCiorna(e.target.value);
                if (dinLipire.current) dinLipire.current = false;
                else setScurtat(false);
              }}
              onPaste={(e) => {
                if (inZbor) return;
                const t = e.currentTarget;
                const lipit = e.clipboardData.getData("text").replace(/\r\n?/g, "\n");
                dinLipire.current = true;
                setScurtat(t.value.length - (t.selectionEnd - t.selectionStart) + lipit.length > LIMITA_TEXT);
                // O lipire care nu schimbă nimic (câmpul plin) nu aduce `change`: următoarea editare șterge anunțul.
                setTimeout(() => {
                  dinLipire.current = false;
                });
              }}
              onKeyDown={(e) => {
                if (e.key !== "Enter" || e.shiftKey || e.nativeEvent.isComposing || e.keyCode === 229) return;
                e.preventDefault();
                if (!inZbor) trimiteCiorna();
              }}
              className="min-w-0 flex-1 resize-none rounded-md border border-foreground/15 bg-card px-3 py-2 text-sm outline-none placeholder:text-muted-foreground focus-visible:border-ring focus-visible:ring-2 focus-visible:ring-ring/50 aria-disabled:opacity-60"
            />
            <Button
              type="submit"
              variant={inZbor ? "secondary" : "default"}
              className={cn(FARA_MISCARE, "h-9 min-w-20")}
              disabled={!inZbor && (ciorna.trim() === "" || plin)}
            >
              {inZbor ? "Oprește" : "Trimite"}
            </Button>
          </div>
          {scurtat && (
            <p id="chat-scurtat" className="text-xs text-muted-foreground">
              Textul a fost scurtat la 4{"\u00a0"}000 de caractere.
            </p>
          )}
          {numarator && (
            <p id="chat-numarator" className="text-xs text-muted-foreground tabular-nums">
              {numarator}
            </p>
          )}
        </form>
        <p className="text-xs text-muted-foreground">Răspunsurile sunt scrise de un model AI și pot greși. Cifrele din pagină sunt cele de referință.</p>
      </div>
    </div>,
    document.body,
  );
}
