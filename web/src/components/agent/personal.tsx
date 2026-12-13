"use client";

// Personalul din tabloul operațional al serverului: „Unde e nevoie de oameni” la admin și cifrele pe zone pentru
// tabel și pentru echipa angajatului. Se încarcă prin `next/dynamic` din `staff/aplicatie.tsx` doar cu AGENT_UI=1 și
// cu panoul legat la server; cu flagul oprit, nimic de aici nu ajunge în browser.
import { useEffect, useMemo } from "react";
import { CircleCheck, FlaskConical } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import {
  INCEPUT_REZERVA,
  TEXT_MUTARI,
  TEXT_NICIUN_LOC,
  TEXT_NIMENI_LIBER,
  type VederePersonal,
  carduri,
  partiRezerva,
  textDeLa,
  textFixati,
  textInca,
  textPeDrum,
  textSursa,
  vederePersonal,
} from "@/lib/agent/posturi";
import { numar, plural } from "@/lib/romana";
import type { Post, PosturiServer } from "@/lib/agent/tipuri";
import { usePosturi } from "@/lib/agent/use-agent";

/**
 * Nu desenează nimic: dă aplicației, prin `onVedere`, ce știe panoul despre personal de pe server, de fiecare dată
 * când se schimbă. `admin` citește din magazinul secțiunii „Agent”; angajatul, dintr-unul care cere doar personalul.
 */
export function SursaPersonal({ admin, onVedere }: { admin: boolean; onVedere: (v: VederePersonal) => void }) {
  const parte = usePosturi(admin);
  const vedere = useMemo(() => vederePersonal(parte), [parte]);
  useEffect(() => onVedere(vedere), [vedere, onVedere]);
  return null;
}

/** Cifre de angajați: violet, ca peste tot în panou. */
const Angajati = ({ children }: { children: React.ReactNode }) => <span className="font-medium text-angajat">{children}</span>;

function CardPost({ post }: { post: Post }) {
  const { loc, necesar, prezenti, peDrum, fixati, lipsa, eticheta, detaliu, deLaMs } = post;
  const lipsaText = plural(lipsa, "angajat", "angajați");
  return (
    <li className="flex min-w-0 flex-col gap-1.5 rounded-lg border border-foreground/8 bg-foreground/3 p-3.5">
      <div className="flex items-baseline justify-between gap-3">
        <h3 className="min-w-0 font-heading text-base font-semibold">{loc.nume}</h3>
        <p className="shrink-0 text-xs whitespace-nowrap text-muted-foreground">
          ai <Angajati>{numar(prezenti)}</Angajati> din <Angajati>{numar(necesar)}</Angajati>
        </p>
      </div>
      <p className="font-heading text-2xl">
        Mai trebuie <span className="text-angajat">{lipsaText}</span>
      </p>
      <div className="flex flex-col gap-0.5 text-xs text-muted-foreground">
        {peDrum > 0 && <p>{textPeDrum(peDrum)}</p>}
        {eticheta && <p>{eticheta}</p>}
        {detaliu && <p>{detaliu}</p>}
        {deLaMs !== undefined && <p>{textDeLa(deLaMs)}</p>}
        {fixati > 0 && <p>{textFixati(fixati)}</p>}
      </div>
    </li>
  );
}

function Rezerva({ date }: { date: PosturiServer }) {
  const parti = partiRezerva(date.rezerva);
  if (parti === null) return null;
  if (parti.length === 0) return <p className="text-sm">{TEXT_NIMENI_LIBER}</p>;
  return (
    <p className="text-sm">
      {INCEPUT_REZERVA}{" "}
      {parti.map((p, i) => (
        <span key={p.rest}>
          {i > 0 && <span className="text-muted-foreground"> · </span>}
          <Angajati>{p.n}</Angajati> {p.rest}
        </span>
      ))}
    </p>
  );
}

/**
 * „Unde e nevoie de oameni” din tabloul operațional al serverului: un card pe fiecare loc căruia îi lipsesc oameni,
 * cel mai grav întâi, fără mutări calculate în browser. Mutările le propune agentul; „Vezi deciziile” duce la el.
 */
export function NevoiServer({ vedere, onDecizii }: { vedere: VederePersonal; onDecizii: () => void }) {
  const date = vedere.fel === "server" ? vedere.date : null;
  const lista = useMemo(() => (date ? carduri(date.posturi) : null), [date]);
  return (
    <Card>
      <CardHeader>
        <CardTitle>Unde e nevoie de oameni</CardTitle>
        {date && (
          <CardDescription className="flex flex-wrap items-center gap-x-2 gap-y-0.5">
            <span>{textSursa(date.laMs)}</span>
            {date.simulat && (
              <span className="flex items-center gap-1.5 font-medium text-foreground">
                <FlaskConical aria-hidden className="size-3.5" />
                Date simulate
              </span>
            )}
          </CardDescription>
        )}
      </CardHeader>
      <CardContent className="@container flex flex-col gap-3 wrap-anywhere">
        {vedere.fel === "se_citeste" ? (
          <p role="status" className="text-sm text-muted-foreground">
            Se citește tabloul operațional…
          </p>
        ) : vedere.fel === "fara_date" ? (
          <p role="status" className="text-base">
            {vedere.text}
          </p>
        ) : date && lista ? (
          <>
            <Rezerva date={date} />
            {lista.carduri.length === 0 ? (
              <p className="flex items-center gap-2 text-base">
                <CircleCheck aria-hidden className="size-5 text-muted-foreground" />
                {TEXT_NICIUN_LOC}
              </p>
            ) : (
              <ul className="grid gap-2.5 @md:grid-cols-2">
                {lista.carduri.map((p, i) => (
                  <CardPost key={`${p.loc.fel}:${p.loc.id}:${i}`} post={p} />
                ))}
              </ul>
            )}
            {lista.inca > 0 && <p className="text-xs text-muted-foreground">{textInca(lista.inca)}</p>}
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1 border-t border-foreground/8 pt-3">
              <p className="text-xs text-muted-foreground">{TEXT_MUTARI}</p>
              <Button variant="ghost" size="lg" className="h-11 px-3 lg:h-8" onClick={onDecizii}>
                Vezi deciziile
              </Button>
            </div>
          </>
        ) : null}
      </CardContent>
    </Card>
  );
}
