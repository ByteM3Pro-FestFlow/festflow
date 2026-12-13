import NumberFlow from "@number-flow/react";
import { ChevronRight, Users } from "lucide-react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import type { DinServer } from "@/lib/agent/posturi";
import type { ZonaId } from "@/lib/harta";
import { nivel } from "@/lib/incarcare";
import type { StareZona } from "@/lib/simulare";
import { cn } from "@/lib/utils";
import { Eticheta, InelMare, Numar, tendinta } from "./piese";

const APROAPE_PLIN = 0.8;

function Rand({ nume, children }: { nume: string; children: React.ReactNode }) {
  return (
    <div className="flex items-baseline justify-between gap-3 border-b border-foreground/8 py-2 first:pt-0 last:border-0 last:pb-0">
      <dt className="text-sm text-muted-foreground">{nume}</dt>
      <dd className="text-sm font-medium">{children}</dd>
    </div>
  );
}

/** Câți angajați sunt în zonă față de câți trebuie, la 1 angajat la 250 de vizitatori. */
export function Echipa({ prezenti, necesar }: { prezenti: number; necesar: number | null }) {
  const lipsa = necesar === null ? 0 : necesar - prezenti;
  return (
    <div className="flex flex-col gap-2 border-t border-foreground/8 pt-3">
      <div className="flex items-center justify-between gap-3 text-sm">
        <span className="flex items-center gap-2">
          <Users aria-hidden className="size-4 text-angajat" /> Angajați în zonă
        </span>
        <span>
          <span className="font-medium">{prezenti}</span>
          <span className="text-muted-foreground"> din {necesar ?? "–"} necesari</span>
        </span>
      </div>
      {necesar !== null && (
        <span className="h-1 overflow-hidden rounded-full bg-foreground/8" aria-hidden>
          <span
            className="block h-full rounded-full bg-angajat transition-[width] duration-300"
            style={{ width: `${necesar === 0 ? 100 : Math.min(100, (prezenti / necesar) * 100)}%` }}
          />
        </span>
      )}
      <p className="text-xs text-muted-foreground">
        {necesar === null
          ? "Prea puțini oameni în zonă ca să calculăm necesarul."
          : lipsa > 0
            ? `${lipsa === 1 ? "Lipsește un coleg" : `Lipsesc ${lipsa} colegi`}. Adminul poate chema oameni din alte zone.`
            : `Echipa e completă${lipsa < 0 ? `, cu ${-lipsa} în plus` : ""}.`}
      </p>
    </div>
  );
}

/**
 * Echipa zonei din tabloul operațional al serverului (AGENT_UI=1): prezenți din necesari, cum îi numără serverul.
 * „fără date” când tabloul nu mai vine, „–” cât se citește sau când serverul nu are un post în zonă.
 */
export function EchipaDinServer({ vedere, zona }: { vedere: DinServer; zona: ZonaId }) {
  const p = vedere.fel === "server" ? (vedere.peZona[zona] ?? null) : null;
  return (
    <div className="flex flex-col gap-2 border-t border-foreground/8 pt-3">
      <div className="flex items-center justify-between gap-3 text-sm">
        <span className="flex items-center gap-2">
          <Users aria-hidden className="size-4 text-angajat" /> Angajați în zonă
        </span>
        {vedere.fel === "fara_date" ? (
          <span className="text-muted-foreground">fără date</span>
        ) : p ? (
          <span>
            <span className="font-medium text-angajat">{p.prezenti}</span>
            <span className="text-muted-foreground"> din {p.necesar} necesari</span>
          </span>
        ) : (
          <span className="text-muted-foreground">–</span>
        )}
      </div>
      {p && (
        <span className="h-1 overflow-hidden rounded-full bg-foreground/8" aria-hidden>
          <span
            className="block h-full rounded-full bg-angajat transition-[width] duration-300"
            style={{ width: `${p.necesar === 0 ? 100 : Math.min(100, (p.prezenti / p.necesar) * 100)}%` }}
          />
        </span>
      )}
      <p className="text-xs text-muted-foreground">
        {vedere.fel === "fara_date"
          ? vedere.text
          : vedere.fel === "se_citeste"
            ? "Se citește tabloul operațional…"
            : !p
              ? "Tabloul operațional nu are un post în această zonă."
              : p.lipsa > 0
                ? `${p.lipsa === 1 ? "Lipsește un coleg" : `Lipsesc ${p.lipsa} colegi`}${p.peDrum > 0 ? `, iar ${p.peDrum === 1 ? "unul este" : `${p.peDrum} sunt`} pe drum` : ""}. Mutările le propune agentul.`
                : `Echipa e completă${p.peDrum > 0 ? `; ${p.peDrum === 1 ? "unul este" : `${p.peDrum} sunt`} pe drum` : ""}.`}
      </p>
    </div>
  );
}

/** Zona angajatului: cât de plină e, câți oameni are și încotro merge. `children` este rândul despre echipă. */
export function ZonaMea({ zona, eticheta, minute, children }: { zona: StareZona; eticheta: string; minute: number; children: React.ReactNode }) {
  const n = zona.incarcare === null ? null : nivel(zona.incarcare);
  return (
    <Card>
      <CardContent className="flex flex-col gap-4">
        <div className="flex items-start justify-between gap-3">
          <div>
            <Eticheta>{eticheta}</Eticheta>
            <h2 className="font-heading text-2xl">{zona.nume}</h2>
          </div>
          {n && (
            <span className="flex shrink-0 items-center gap-1.5 text-sm text-muted-foreground">
              <n.Icon aria-hidden className={cn("size-4", n.text)} /> {n.nume}
            </span>
          )}
        </div>
        <div className="flex items-center gap-5">
          {n && zona.incarcare !== null && (
            <InelMare parte={zona.incarcare} className={n.text}>
              <span className="font-heading text-4xl">
                <NumberFlow value={Math.round(zona.incarcare * 100)} suffix="%" transformTiming={{ duration: 300, easing: "ease-out" }} />
              </span>
              <span className="text-xs text-muted-foreground">din capacitate</span>
            </InelMare>
          )}
          <dl className="flex min-w-0 flex-1 flex-col">
            <Rand nume="Oameni acum"><Numar valoare={zona.oameni} /></Rand>
            <Rand nume={`Față de acum ${minute} min`}>{tendinta(zona.tendinta)}</Rand>
            <Rand nume="Timp mediu">{zona.timpMediu === null ? "–" : `${zona.timpMediu} min`}</Rand>
            {zona.incarcareOra !== null && <Rand nume="Peste o oră">{Math.round(zona.incarcareOra * 100)}%</Rand>}
          </dl>
        </div>
        {children}
      </CardContent>
    </Card>
  );
}

/** Zonele trecute de 80% din capacitate, cea mai plină întâi. Fără ele, cardul nu apare. */
export function DeUrmarit({ zone, onZona }: { zone: StareZona[]; onZona: (z: ZonaId) => void }) {
  const pline = zone.filter((z) => (z.incarcare ?? 0) >= APROAPE_PLIN).sort((a, b) => (b.incarcare ?? 0) - (a.incarcare ?? 0));
  if (pline.length === 0) return null;
  return (
    <Card>
      <CardHeader>
        <CardTitle>De urmărit</CardTitle>
      </CardHeader>
      <CardContent className="-mb-(--card-spacing) flex flex-col px-0">
        {pline.map((z) => {
          const n = nivel(z.incarcare ?? 0);
          return (
            <button
              key={z.id}
              type="button"
              onClick={() => onZona(z.id)}
              className="flex min-h-11 items-center gap-3 border-t border-foreground/8 px-(--card-spacing) py-2 text-left outline-none hover:bg-foreground/5 focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-inset"
            >
              <n.Icon aria-hidden className={cn("size-4 shrink-0", n.text)} />
              <span className="flex-1">
                <span className="block text-sm font-medium">{z.nume}</span>
                <span className="block text-xs text-muted-foreground">{n.nume}</span>
              </span>
              <span className="font-mono text-sm">{Math.round((z.incarcare ?? 0) * 100)}%</span>
              <ChevronRight aria-hidden className="size-4 text-muted-foreground" />
            </button>
          );
        })}
      </CardContent>
    </Card>
  );
}
