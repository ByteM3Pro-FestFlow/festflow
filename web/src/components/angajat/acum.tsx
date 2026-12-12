import NumberFlow from "@number-flow/react";
import { ChevronRight, LogOut, Users, WifiOff } from "lucide-react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { seteazaAngajat } from "@/lib/angajat";
import type { ZonaId } from "@/lib/harta";
import { nivel } from "@/lib/incarcare";
import { MOBILI } from "@/lib/personal";
import { ora } from "@/lib/program";
import { type CardArtist, type StareZona, afiseaza } from "@/lib/simulare";
import type { Tura } from "@/lib/tura";
import { cn } from "@/lib/utils";
import { Misiune } from "./misiune";
import { Eticheta, InelMare, Numar, tendinta } from "./piese";
import type { Seara } from "./use-seara";

const APROAPE_PLIN = 0.8;

function Rand({ nume, children }: { nume: string; children: React.ReactNode }) {
  return (
    <div className="flex items-baseline justify-between gap-3 border-b border-foreground/8 pb-2 last:border-0 last:pb-0">
      <dt className="text-sm text-muted-foreground">{nume}</dt>
      <dd className="text-base font-medium">{children}</dd>
    </div>
  );
}

/** Câți angajați sunt în zonă față de câți trebuie, la 1 angajat la 250 de vizitatori. */
function Echipa({ prezenti, necesar }: { prezenti: number; necesar: number | null }) {
  const lipsa = necesar === null ? 0 : necesar - prezenti;
  return (
    <div className="flex flex-col gap-2 rounded-lg bg-foreground/3 p-3 ring-1 ring-foreground/8">
      <div className="flex items-center justify-between gap-3 text-sm">
        <span className="flex items-center gap-2">
          <Users aria-hidden className="size-4 text-angajat" /> Angajați în zonă
        </span>
        <span>
          <span className="text-base font-medium">{prezenti}</span>
          <span className="text-muted-foreground"> din {necesar ?? "–"} necesari</span>
        </span>
      </div>
      {necesar !== null && (
        <span className="h-1.5 overflow-hidden rounded-full bg-foreground/8" aria-hidden>
          <span
            className="block h-full rounded-full bg-angajat transition-[width] duration-700"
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

function ZonaMea({ zona, eticheta, minute, children }: { zona: StareZona; eticheta: string; minute: number; children: React.ReactNode }) {
  const n = zona.incarcare === null ? null : nivel(zona.incarcare);
  return (
    <Card className="lumina [--lumina:var(--angajat)]">
      <CardContent className="flex flex-col gap-4">
        <div className="flex items-start justify-between gap-3">
          <div>
            <Eticheta>{eticheta}</Eticheta>
            <h2 className="font-heading text-2xl">{zona.nume}</h2>
          </div>
          {n && (
            <span className="flex shrink-0 items-center gap-1.5 rounded-full bg-foreground/5 px-3 py-1 text-sm ring-1 ring-foreground/8">
              <n.Icon aria-hidden className={cn("size-4", n.text)} /> {n.nume}
            </span>
          )}
        </div>
        <div className="flex items-center gap-5">
          {n && zona.incarcare !== null && (
            <InelMare parte={zona.incarcare} className={n.text}>
              <span className="font-heading text-4xl">
                <NumberFlow value={Math.round(zona.incarcare * 100)} suffix="%" transformTiming={{ duration: 450, easing: "ease-out" }} />
              </span>
              <span className="text-xs text-muted-foreground">din capacitate</span>
            </InelMare>
          )}
          <dl className="flex min-w-0 flex-1 flex-col gap-2">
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

function Tigla({ titlu, nota, lumina, children }: { titlu: string; nota: React.ReactNode; lumina: string; children: React.ReactNode }) {
  return (
    <Card className={cn("lumina", lumina)}>
      <CardContent className="flex h-full flex-col justify-between gap-2">
        <h3 className="text-xs text-muted-foreground">{titlu}</h3>
        <p className="truncate font-heading text-3xl">{children}</p>
        <p className="text-xs text-muted-foreground">{nota}</p>
      </CardContent>
    </Card>
  );
}

function cand(a: CardArtist, timp: number) {
  if (a.stare === "live") return "acum pe scenă";
  const m = Math.max(0, a.start - timp);
  return m < 60 ? `în ${m} min` : `în ${Math.floor(m / 60)} h ${m % 60} min`;
}

export function Acum({ seara, tura, onZona }: { seara: Seara; tura: Tura; onZona: (z: ZonaId) => void }) {
  const { zone, situatie, artisti, timp, personal } = seara;
  const cuCapacitate = zone.filter((z) => z.incarcare !== null);
  const ceaMaiPlina = cuCapacitate.reduce<StareZona | undefined>((a, b) => (!a || (b.incarcare ?? 0) > (a.incarcare ?? 0) ? b : a), undefined);
  const zona = tura.mobil ? ceaMaiPlina : zone.find((z) => z.id === tura.zona);
  const artist = artisti.find((a) => a.stare === "upcoming") ?? artisti.find((a) => a.stare === "live");
  const pline = cuCapacitate.filter((z) => (z.incarcare ?? 0) >= APROAPE_PLIN).sort((a, b) => (b.incarcare ?? 0) - (a.incarcare ?? 0));

  return (
    <>
      <div className="flex items-center gap-3">
        <span aria-hidden className="grid size-11 shrink-0 place-items-center rounded-full bg-angajat/20 font-heading text-lg text-angajat ring-1 ring-angajat/40">
          {tura.eu.nume.slice(0, 1).toUpperCase()}
        </span>
        <div className="min-w-0 flex-1">
          <h2 className="truncate font-heading text-2xl">Salut, {tura.eu.nume}</h2>
          <p className="text-sm text-muted-foreground">{tura.mobil ? "Nu ai zonă fixă: mergi unde e nevoie." : `Ești la ${zona?.nume ?? tura.zona}.`}</p>
        </div>
        <button
          type="button"
          onClick={() => seteazaAngajat(null)}
          className="flex min-h-11 items-center gap-1.5 rounded-full px-3 text-sm text-muted-foreground outline-none hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring"
        >
          <LogOut aria-hidden className="size-4" /> Nu ești tu?
        </button>
      </div>

      <Misiune tura={tura} zone={zone} personal={personal} />

      {zona && (
        <ZonaMea zona={zona} eticheta={tura.mobil ? "Cea mai plină zonă" : "Zona ta"} minute={seara.legat ? 15 : 30}>
          {tura.mobil ? (
            <p className="flex items-center gap-2 rounded-lg bg-foreground/3 p-3 text-sm ring-1 ring-foreground/8">
              <Users aria-hidden className="size-4 shrink-0 text-angajat" />
              <span>
                Echipa fără zonă fixă: <span className="text-base font-medium">{personal[MOBILI]}</span> colegi
              </span>
            </p>
          ) : (
            <Echipa prezenti={personal[zona.id] ?? 0} necesar={zona.necesar} />
          )}
        </ZonaMea>
      )}

      <section aria-label="Situația acum" className="grid grid-cols-2 gap-3">
        <Tigla
          lumina="[--lumina:var(--bilet)]"
          titlu="În incintă"
          nota={
            <>
              <span className="text-foreground">{afiseaza(situatie.bilet)}</span> cu bilet ·{" "}
              <span className="text-foreground">{afiseaza(situatie.promenada)}</span> promenadă
            </>
          }
        >
          <Numar valoare={situatie.total} />
        </Tigla>
        <Tigla lumina="[--lumina:var(--promenada)]" titlu="Sosesc în 30 min" nota="cu bilet, după ETA">
          <Numar valoare={situatie.sosesc30} />
        </Tigla>
        <Tigla lumina="[--lumina:var(--ff-glow)]" titlu="Au plecat" nota="în ultima oră">
          <Numar valoare={situatie.plecatiOra} />
        </Tigla>
        <Tigla
          lumina="[--lumina:var(--primary)]"
          titlu={artist?.stare === "live" ? "Pe scenă" : "Urmează pe scenă"}
          nota={artist ? `${ora(artist.start)} · ${cand(artist, timp)} · prognoză ${afiseaza(artist.prognoza)}` : "Programul s-a încheiat"}
        >
          {artist?.nume ?? "–"}
        </Tigla>
      </section>

      {(pline.length > 0 || seara.cazut) && (
        <Card>
          <CardHeader>
            <CardTitle>De urmărit</CardTitle>
          </CardHeader>
          <CardContent className="-mb-(--card-spacing) flex flex-col px-0">
            {seara.cazut && (
              <p className="flex items-center gap-3 border-t border-foreground/8 px-(--card-spacing) py-3 text-sm">
                <WifiOff aria-hidden className="size-4 shrink-0 text-muted-foreground" />
                Fără legătură cu serverul. Vezi cifrele de la ultima citire.
              </p>
            )}
            {pline.map((z) => {
              const n = nivel(z.incarcare ?? 0);
              return (
                <button
                  key={z.id}
                  type="button"
                  onClick={() => onZona(z.id)}
                  className="flex min-h-12 items-center gap-3 border-t border-foreground/8 px-(--card-spacing) py-2 text-left outline-none hover:bg-foreground/5 focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-inset"
                >
                  <n.Icon aria-hidden className={cn("size-5 shrink-0", n.text)} />
                  <span className="flex-1">
                    <span className="block text-base font-medium">{z.nume}</span>
                    <span className="block text-xs text-muted-foreground">{n.nume}</span>
                  </span>
                  <span className="font-mono text-base">{Math.round((z.incarcare ?? 0) * 100)}%</span>
                  <ChevronRight aria-hidden className="size-4 text-muted-foreground" />
                </button>
              );
            })}
          </CardContent>
        </Card>
      )}
    </>
  );
}
