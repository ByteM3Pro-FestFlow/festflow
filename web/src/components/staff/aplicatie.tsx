"use client";

import "./hig.css";
import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";
import dynamic from "next/dynamic";
import Link from "next/link";
import { MotionConfig } from "motion/react";
import { ArrowUpRight, Bot, ChartSpline, FlaskConical, Gauge, LayoutGrid, Map as HartaIcon, Pause, Play, RotateCcw, X } from "lucide-react";
import type { AgentiiPeHarta as Agentii } from "@/components/agent/harta-agent";
import { Intrare } from "@/components/angajat/intrare";
import { Misiune } from "@/components/angajat/misiune";
import { DeUrmarit, Echipa, EchipaDinServer, MobilDinServer, ZonaMea } from "@/components/angajat/zona-mea";
import { Zone } from "@/components/angajat/zone";
import { ContinuousTabs } from "@/components/continuous-tabs";
import { ButonDemo } from "@/components/demo";
import { HartaLive } from "@/components/live/harta-live";
import { SeIntampla } from "@/components/live/pagina-live";
import { Artisti } from "@/components/panou/artisti";
import { Cifre } from "@/components/panou/cifre";
import { GraficSeara } from "@/components/panou/grafic-seara";
import { Silueta } from "@/components/panou/mici";
import { ETICHETA_LOCAL, ETICHETA_PANOU, Nevoi } from "@/components/panou/nevoi";
import { ZoneDePromovat } from "@/components/panou/promovare";
import { Senzori } from "@/components/panou/senzori";
import { TabelZone } from "@/components/panou/tabel-zone";
import { Button } from "@/components/ui/button";
import { Slider } from "@/components/ui/slider";
import type { DinServer, VederePersonal } from "@/lib/agent/posturi";
import type { Decizie, Loc } from "@/lib/agent/tipuri";
import { seteazaAngajat, useAngajat } from "@/lib/angajat";
import { type Cerere, cerePromovare, confirma, creeazaCerere, mobiliLiberi, rezervati, termina } from "@/lib/cereri";
import type { ZonaId } from "@/lib/harta";
import { MOBILI, nevoi } from "@/lib/personal";
import { ARTISTI, SEARA_MIN, ora } from "@/lib/program";
import { plural } from "@/lib/romana";
import type { StareZona } from "@/lib/simulare";
import type { Selectie } from "@/lib/simulator";
import { reiaDemo, reiaEchipa, schimba, schimbaCeasul } from "@/lib/stare-demo";
import { cereriAcum, deschiseAdmin, inRezerva, vede } from "@/lib/cereri-acum";
import { type Tura, tura as situatiaTurei } from "@/lib/tura";
import { idCardPoarta } from "@/lib/spre-intrari";
import { cn } from "@/lib/utils";
import { type Seara, useSeara } from "./use-seara";

export type Rol = "admin" | "user";

const SECTIUNI = [
  { id: "acum", nume: "Acum", Icon: Gauge },
  { id: "harta", nume: "Hartă", Icon: HartaIcon },
  { id: "seara", nume: "Seara", Icon: ChartSpline },
  { id: "zone", nume: "Zone", Icon: LayoutGrid },
] as const;
// Codul secțiunii „Agent” (componentele, magazinul, rețeaua lui) se încarcă doar când secțiunea e pornită și se
// arată: cu AGENT_UI nesetat, nimic din el nu ajunge să ruleze în browser.
const PaginaAgent = dynamic(() => import("@/components/agent/pagina").then((m) => m.PaginaAgent), { ssr: false });
const AsteaptaAccept = dynamic(() => import("@/components/agent/numar").then((m) => m.AsteaptaAccept), { ssr: false });
// Angajații trimiși de agent, pentru hartă: tot din magazinul secțiunii, deci tot doar cu ea pornită. Nu desenează
// nimic; harta stă în aplicație, pe același loc, și primește insignele când sosesc.
const AgentiiPeHarta = dynamic(() => import("@/components/agent/harta-agent").then((m) => m.AgentiiPeHarta), { ssr: false });
// Personalul din tabloul operațional al serverului („Unde e nevoie de oameni”, tabelul zonelor, echipa angajatului):
// tot doar cu AGENT_UI=1 și cu panoul legat la server. `SursaPersonal` nu desenează nimic; dă aplicației ce știe.
const SursaPersonal = dynamic(() => import("@/components/agent/personal").then((m) => m.SursaPersonal), { ssr: false });
const NevoiServer = dynamic(() => import("@/components/agent/personal").then((m) => m.NevoiServer), { ssr: false });
const LOCAL: VederePersonal = { fel: "local" };
const SE_CITESTE: VederePersonal = { fel: "se_citeste" };
const dinServer = (v: VederePersonal | null): DinServer | undefined =>
  v?.fel === "server" || v?.fel === "fara_date" || v?.fel === "se_citeste" ? v : undefined;
const etichetaCalcul = (v: VederePersonal | null) => (v?.fel === "local" ? ETICHETA_LOCAL : v?.fel === "panou" ? ETICHETA_PANOU : undefined);
// Id-ul cardului unei decizii, ca în `decizie-piese.tsx` (`idCard`); scris aici din același motiv.
const idCard = (decizieId: string) => `flux-alege-${decizieId}`;
// Numele accesibil al butonului „Agent” vine din `numar.tsx` (`NUME_AGENT`), prin aceste id-uri; scrise aici, nu
// importate, ca modulul agentului să nu se încarce cu secțiunea oprită. Până se încarcă, numele este textul butonului.

// Secțiunea din care adminul supraveghează agentul de operațiuni; există doar cu AGENT_UI=1 (web/src/lib/agent/flag.ts).
const AGENT = { id: "agent", nume: "Agent", Icon: Bot } as const;
type Sectiune = (typeof SECTIUNI)[number]["id"] | typeof AGENT.id;

const ROLURI = [
  { href: "/admin", nume: "Admin", rol: "admin" },
  { href: "/user", nume: "Angajat", rol: "user" },
] as const;

// Viteza: minute din seară pe secundă reală.
const VITEZE = [
  { id: "1", label: "1×" },
  { id: "3", label: "3×" },
  { id: "6", label: "6×" },
];

// De la această lățime există bara laterală, iar harta stă pe „Acum”, lângă cifre; mai jos are fila ei.
const LAT = "(min-width: 64rem)";
const useLat = () =>
  useSyncExternalStore(
    (f) => {
      const m = matchMedia(LAT);
      m.addEventListener("change", f);
      return () => m.removeEventListener("change", f);
    },
    () => matchMedia(LAT).matches,
    () => false,
  );

const inlocuieste = (cereri: Cerere[], noua: Cerere) => cereri.map((c) => (c.id === noua.id ? noua : c));

/** De unde vin cifrele și dacă mai vin. „Date simulate” rămâne vizibil cât datele nu sunt de la vizitatori reali. */
function Stare({ seara, className }: { seara: Seara; className?: string }) {
  return (
    <p className={cn("flex items-center gap-x-2 text-xs text-muted-foreground", className)}>
      <span className="flex items-center gap-1.5 font-medium text-foreground">
        {seara.simulate && <FlaskConical aria-hidden className="size-3.5" />}
        {seara.simulate ? "Date simulate" : "Date reale"}
      </span>
      <span role="status" className="flex items-center gap-1.5">
        <i className={cn("size-1.5 rounded-full", seara.live ? "bg-lejer" : "bg-aproape-plin")} />
        {seara.sursa === "cauta" ? "Se caută serverul" : seara.cazut ? "Fără legătură" : seara.live ? "Live" : "Pauză"}
      </span>
    </p>
  );
}

/**
 * Ce are de făcut adminul: unde lipsesc oameni și ce zone pierd public. `personal` (doar cu AGENT_UI=1): de unde vine
 * personalul. De pe server, blocul arată tabloul operațional și nu pornește sondaje; altfel, calculul din panou.
 */
function Dispecerat({
  seara,
  personal: sursa,
  rezerva,
  onDecizii,
}: {
  seara: Seara;
  personal: VederePersonal | null;
  /** Panoul știe sigur că e pe rezervă (`inRezerva`): doar atunci are voie să arate și să mute personalul numărat în browser. */
  rezerva: boolean;
  onDecizii: () => void;
}) {
  const { personal, cereri, timp, acum, legat } = seara;
  const laConfirmare = ({ id }: Cerere) =>
    schimba((s) => {
      const c = s.cereri.find((x) => x.id === id);
      if (!c || c.inchisa) return {};
      const gata = confirma(c, s.personal, Date.now());
      return { personal: gata.personal, cereri: inlocuieste(s.cereri, gata.cerere) };
    });
  const laAnulare = ({ id }: Cerere) =>
    schimba((s) => ({
      cereri: s.cereri.map((c) => (c.id === id && !c.inchisa ? { ...c, inchisa: { anulata: true, alesi: [] } } : c)),
    }));
  return (
    <>
      {dinServer(sursa) ? (
        <NevoiServer vedere={sursa!} onDecizii={onDecizii} />
      ) : (
      <Nevoi
        eticheta={etichetaCalcul(sursa)}
        lista={nevoi(seara.toateZonele, personal, rezervati(cereri))}
        server={legat}
        cereri={cereri.filter((c) => !c.promovare)}
        acum={acum}
        onIntreaba={(n) => schimba((s) => ({ cereri: [...s.cereri, creeazaCerere(n, s.personal, timp, Date.now())] }))}
        onConfirma={laConfirmare}
        onAnuleaza={laAnulare}
      />
      )}
      <ZoneDePromovat
        lista={seara.promovare}
        masoara={(c) => seara.masoara(c.zona, c.trimisa)}
        liberi={mobiliLiberi(personal, cereri)}
        cereri={rezerva ? cereri.filter((c) => c.promovare) : []}
        faraPersonal={!rezerva}
        acum={acum}
        onIntreaba={(p) =>
          schimba((s) => {
            const liberi = mobiliLiberi(s.personal, s.cereri);
            return liberi === 0 ? {} : { cereri: [...s.cereri, cerePromovare(p, liberi, timp, Date.now())] };
          })
        }
        onConfirma={laConfirmare}
        onAnuleaza={laAnulare}
        onTermina={({ id }) =>
          schimba((s) => {
            const c = s.cereri.find((x) => x.id === id);
            if (!c) return {};
            const gata = termina(c, s.personal);
            return { personal: gata.personal, cereri: inlocuieste(s.cereri, gata.cerere) };
          })
        }
      />
    </>
  );
}

/** Ce are de făcut angajatul: cererea adminului, apoi zona lui. */
function Tura({ seara, tura, onZona, server }: { seara: Seara; tura: Tura | null; onZona: (z: ZonaId) => void; server?: DinServer }) {
  const { toateZonele: zone, personal } = seara;
  if (!tura) return <Intrare />;
  const cuCapacitate = zone.filter((z) => z.incarcare !== null);
  const ceaMaiPlina = cuCapacitate.reduce<StareZona | undefined>((a, b) => (!a || (b.incarcare ?? 0) > (a.incarcare ?? 0) ? b : a), undefined);
  const zona = tura.mobil ? ceaMaiPlina : zone.find((z) => z.id === tura.zona);
  return (
    <>
      <div className="flex items-baseline justify-between gap-3 px-1">
        <p className="min-w-0 truncate text-sm">
          <span className="font-medium">{tura.eu.nume}</span>
          <span className="text-muted-foreground"> · {tura.mobil ? "fără zonă fixă" : (zona?.nume ?? tura.zona)}</span>
        </p>
        <button
          type="button"
          onClick={() => seteazaAngajat(null)}
          className="shrink-0 rounded-sm text-sm text-primary outline-none hover:underline focus-visible:ring-2 focus-visible:ring-ring"
        >
          Nu ești tu?
        </button>
      </div>
      <Misiune tura={tura} zone={zone} personal={personal} />
      {zona && (
        <ZonaMea zona={zona} eticheta={tura.mobil ? "Cea mai plină zonă" : "Zona ta"} minute={seara.legat ? 15 : 30}>
          {tura.mobil && server ? (
            <MobilDinServer vedere={server} />
          ) : tura.mobil ? (
            <p className="border-t border-foreground/8 pt-3 text-sm">
              Echipa fără zonă fixă: <span className="font-medium">{plural(personal[MOBILI], "coleg", "colegi")}</span>
            </p>
          ) : server ? (
            <EchipaDinServer vedere={server} zona={zona.id} />
          ) : (
            <Echipa prezenti={personal[zona.id] ?? 0} necesar={zona.necesar} />
          )}
        </ZonaMea>
      )}
      <DeUrmarit zone={zone} onZona={onZona} />
    </>
  );
}

export function AplicatieStaff({ rol, agent = false }: { rol: Rol; agent?: boolean }) {
  const admin = rol === "admin";
  const cuAgent = admin && agent;
  const sectiuni = cuAgent ? [AGENT, ...SECTIUNI] : SECTIUNI;
  const [artistAles, setArtist] = useState<number | null>(null);
  const seara = useSeara(artistAles);
  const { artist, timp, legat, local, live } = seara;
  const alege = useCallback((i: number) => setArtist((a) => (a === i ? null : i)), []);
  const cont = useAngajat();
  const lat = useLat();
  const [sectiune, setSectiune] = useState<Sectiune>(cuAgent ? "agent" : "acum");
  // Ce e ales pe hartă. De mână se alege doar o zonă; o poartă sau o alee vin doar dintr-o decizie a agentului.
  const [selectie, setSelectie] = useState<Selectie | null>(null);
  const zonaAleasa = selectie?.fel === "zona" ? selectie.id : null;
  // Locul de pe hartă venit dintr-o decizie: bara de deasupra hărții duce înapoi la ea. Orice altă alegere o închide.
  const [dinDecizie, setDinDecizie] = useState<{ decizieId: string; laOra: string; nume: string } | null>(null);
  const setZonaAleasa = (z: ZonaId | null) => {
    setSelectie(z === null ? null : { fel: "zona", id: z });
    setDinDecizie(null);
  };
  // Decizia aleasă în „Agent” rămâne aleasă cât omul se uită pe hartă.
  const [decizieAleasa, setDecizieAleasa] = useState<string | null>(null);
  const textBara = useRef<HTMLParagraphElement>(null);
  const cuHartaEl = useRef<HTMLDivElement>(null);
  const spreHarta = useRef(false);
  const spreCard = useRef<string | null>(null);
  // Personalul de pe server (AGENT_UI=1): ce a dat `SursaPersonal`; fără server, calculul local; fără flag, `null`.
  const [vedereServer, setVedereServer] = useState<VederePersonal | null>(null);
  const personalServer: VederePersonal | null = !agent || seara.sursa === "cauta" ? null : local ? LOCAL : (vedereServer ?? SE_CITESTE);
  // Cererile deschise contează doar când panoul știe sigur că e pe rezervă (`lib/cereri-acum.ts`): cu flagul pornit, nu
  // cât se caută serverul, se citește personalul, vine de pe server sau nu mai vine. Tura angajatului, întrebările noi,
  // cele fără răspuns, vibrația și numărul de lângă „Acum” citesc toate această listă.
  const rezerva = inRezerva(agent, personalServer?.fel);
  const cereri = cereriAcum(seara.cereri, rezerva);
  const tura = !admin && cont ? situatiaTurei(cont, cereri) : null;
  const titlu = useRef<HTMLHeadingElement>(null);
  const spreAgent = useRef(false);
  // Pe server, seara o conduce simulatorul, deci aplicația nu are ce porni sau derula.
  const comenzi = admin && local;

  // O cerere pe care acest tab nu a arătat-o niciodată îl aduce pe angajat pe „Acum”, orice ar privi, și vibrează dacă
  // nu are încă răspunsul lui. Ce s-a văzut nu se uită cât cererile sunt ascunse, deci o cerere care reapare nu mai face nimic.
  const [vazute, setVazute] = useState<ReadonlySet<number>>(() => new Set());
  const [vibratii, setVibratii] = useState(0);
  const vazut = vede(vazute, tura?.deschise ?? [], tura?.eu.id ?? "");
  if (vazut.vazute !== vazute) {
    setVazute(vazut.vazute);
    if (vazut.sari) setSectiune("acum");
    if (vazut.vibreaza) setVibratii((n) => n + 1);
  }
  useEffect(() => {
    // Telefoanele care pot vibrează; pe iPhone rămâne doar cardul.
    if (vibratii > 0) navigator.vibrate?.([140, 70, 140]);
  }, [vibratii]);
  const faraRaspuns = tura?.deschise.filter((c) => !c.raspunsuri.some((r) => r.id === tura.eu.id)).length ?? 0;
  // Ce așteaptă o hotărâre: la admin, cererile deschise; la angajat, cele fără răspuns.
  const deFacut = admin ? deschiseAdmin(cereri) : faraRaspuns;

  // Pe un ecran lat harta nu are secțiunea ei: stă pe „Acum”.
  const peEcran = lat && sectiune === "harta" ? "acum" : sectiune;
  const cuHarta = lat ? peEcran === "acum" : sectiune === "harta";
  const laZona = (z: ZonaId) => {
    setZonaAleasa(z);
    setSectiune(lat ? "acum" : "harta");
  };
  // Locul vine deja potrivit pe hartă de la butonul „Arată pe hartă” (`decizie-piese.tsx`), care nu apare fără el.
  const laLocDecizie = (d: Decizie, loc: Loc, pe: Selectie) => {
    setSelectie(pe);
    setDinDecizie({ decizieId: d.id, laOra: d.laOra, nume: loc.nume });
    setDecizieAleasa(d.id);
    setSectiune(lat ? "acum" : "harta");
    spreHarta.current = true;
  };
  // Bara dispare: focusul rămâne pe hartă, nu cade pe <body>.
  const inchideEvidentierea = () => {
    cuHartaEl.current?.querySelector<HTMLElement>("[data-harta]")?.focus({ preventScroll: true });
    setZonaAleasa(null);
  };
  // „Vezi deciziile” din „Unde e nevoie de oameni”: secțiunea „Agent”, cu focusul pe titlul ei.
  const laDecizii = () => {
    spreAgent.current = true;
    setSectiune("agent");
    window.scrollTo({ top: 0 });
  };
  // Un rând din „Spre intrări” (harta drumului): cardul de personal al porții, în „Agent”.
  const [cardPoarta, setCardPoarta] = useState<{ id: string; pana: number } | null>(null);
  const laPoarta = (poarta: string) => {
    setCardPoarta({ id: idCardPoarta(poarta), pana: Date.now() + 4000 });
    setSectiune("agent");
  };
  // Pagina „Agent” își citește cardurile după ce apare: până atunci focusul stă pe titlul ei, apoi trece pe card.
  // Dacă porțile nu sosesc în câteva secunde, rămâne pe titlu.
  useEffect(() => {
    if (!cardPoarta || peEcran !== "agent") return;
    titlu.current?.focus({ preventScroll: true });
    window.scrollTo({ top: 0 });
    const id = setInterval(() => {
      const card = document.getElementById(cardPoarta.id);
      if (card) {
        card.focus({ preventScroll: true });
        card.scrollIntoView({ block: "center" });
      }
      if (card || Date.now() > cardPoarta.pana) {
        clearInterval(id);
        setCardPoarta(null);
      }
    }, 100);
    return () => clearInterval(id);
  }, [cardPoarta, peEcran]);
  const inapoiLaDecizie = () => {
    if (!dinDecizie) return;
    setDecizieAleasa(dinDecizie.decizieId);
    spreCard.current = idCard(dinDecizie.decizieId);
    setSectiune("agent");
  };
  // După un drum între secțiuni, focusul merge unde continuă omul: pe bara de deasupra hărții sau pe cardul deciziei.
  useEffect(() => {
    if (spreHarta.current && cuHarta && textBara.current) {
      spreHarta.current = false;
      textBara.current.focus({ preventScroll: true });
      textBara.current.parentElement?.scrollIntoView({ block: "start" });
    }
    if (spreAgent.current && peEcran === "agent") {
      spreAgent.current = false;
      titlu.current?.focus({ preventScroll: true });
    }
    if (spreCard.current && peEcran === "agent") {
      const id = spreCard.current;
      spreCard.current = null;
      document.getElementById(id)?.focus();
    }
  });

  // Angajații trimiși de agent; rămân `undefined` cu secțiunea „Agent” oprită, deci harta nu arată nimic în plus.
  const [agentii, setAgentii] = useState<Agentii | undefined>(undefined);
  // Harta, aceeași cu secțiunea „Agent” pornită sau oprită; doar cu ea pornită primește angajații trimiși de agent.
  const harta = (
    <HartaLive
      puncte={seara.puncte}
      ocupare={seara.ocupare}
      sosiri={seara.flux.sosiri}
      plecari={seara.flux.plecari}
      marionete={seara.marionete}
      ales={zonaAleasa}
      senzori={seara.senzori}
      sim={null}
      selectie={selectie}
      onSelectie={(s) => setZonaAleasa(s?.fel === "zona" ? s.id : null)}
      alegere={null}
      agent={agentii}
      laPoarta={cuAgent ? laPoarta : undefined}
    />
  );

  return (
    <MotionConfig reducedMotion="user">
      <div className="hig flex min-h-svh flex-col lg:grid lg:h-svh lg:grid-cols-[15rem_minmax(0,1fr)] lg:overflow-hidden">
        {/* Personalul de pe server: doar cu AGENT_UI=1 și cu panoul legat; nu desenează nimic. */}
        {agent && legat && <SursaPersonal admin={admin} onVedere={setVedereServer} />}
        <aside className="hidden min-h-0 flex-col gap-5 overflow-y-auto border-r border-foreground/8 bg-card px-3 py-4 lg:flex">
          <div className="flex items-center gap-2.5 px-2">
            <i aria-hidden className="grid size-8 shrink-0 place-items-center rounded-md bg-primary text-base font-bold text-primary-foreground not-italic">F</i>
            <div>
              <h1 className="text-lg leading-tight">FestFlow</h1>
              <p className="text-xs text-muted-foreground">Echipa</p>
            </div>
          </div>

          <nav aria-label="Rol" className="grid grid-cols-2 rounded-md bg-foreground/8 p-0.5">
            {ROLURI.map((r) => (
              <Link
                key={r.href}
                href={r.href}
                aria-current={r.rol === rol ? "page" : undefined}
                className={cn(
                  "flex h-7 items-center justify-center rounded-sm text-sm outline-none focus-visible:ring-2 focus-visible:ring-ring",
                  r.rol === rol ? "bg-foreground/15 font-medium" : "text-muted-foreground hover:text-foreground",
                )}
              >
                {r.nume}
              </Link>
            ))}
          </nav>

          <nav aria-label="Secțiuni" className="flex flex-col gap-0.5">
            <h2 className="px-2.5 pb-1 text-xs font-semibold text-muted-foreground">Seara</h2>
            {sectiuni.filter((s) => s.id !== "harta").map(({ id, nume, Icon }) => (
              <button
                key={id}
                type="button"
                aria-current={peEcran === id ? "page" : undefined}
                aria-labelledby={id === "agent" ? "agent-nume-lista" : undefined}
                onClick={() => setSectiune(id)}
                className={cn(
                  "flex h-9 items-center gap-2.5 rounded-md px-2.5 text-left text-base outline-none focus-visible:ring-2 focus-visible:ring-ring",
                  peEcran === id ? "bg-foreground/10 font-medium" : "hover:bg-foreground/5",
                )}
              >
                <Icon aria-hidden className="size-4 text-primary" />
                <span className="flex-1">{nume}</span>
                {id === "acum" && deFacut > 0 && (
                  <span className="text-sm text-muted-foreground">
                    {deFacut}
                    <span className="sr-only">{admin ? " cereri deschise" : " cereri fără răspuns"}</span>
                  </span>
                )}
                {id === "agent" && <AsteaptaAccept fel="lista" nume={nume} />}
              </button>
            ))}
          </nav>

          <nav aria-label="Alte vederi" className="flex flex-col gap-0.5">
            <h2 className="px-2.5 pb-1 text-xs font-semibold text-muted-foreground">Alte vederi</h2>
            <Link href="/live" className="flex h-9 items-center gap-2.5 rounded-md px-2.5 text-base outline-none hover:bg-foreground/5 focus-visible:ring-2 focus-visible:ring-ring">
              <ArrowUpRight aria-hidden className="size-4 text-primary" /> Urmărire
            </Link>
            {/* Camera de control a simulatorului: altă aplicație, servită prin panou, deci o legătură obișnuită. */}
            <a href="/simulare" className="flex h-9 items-center gap-2.5 rounded-md px-2.5 text-base outline-none hover:bg-foreground/5 focus-visible:ring-2 focus-visible:ring-ring">
              <ArrowUpRight aria-hidden className="size-4 text-primary" /> Simulare
            </a>
          </nav>

          <div className="mt-auto flex flex-col gap-3 px-1">
            <ButonDemo agent={cuAgent} />
            <div className="flex flex-col gap-0.5 px-1.5">
              <Stare seara={seara} className="flex-wrap" />
              <p className="text-xs text-muted-foreground">
                {seara.sursa === "cauta" ? " " : legat ? "Cifrele vin de pe server" : "Simulare locală, fără server"}
              </p>
            </div>
          </div>
        </aside>

        <div className="flex min-w-0 flex-1 flex-col lg:overflow-y-auto">
          <header className="sticky top-0 z-30 border-b border-foreground/8 bg-background/80 pt-[env(safe-area-inset-top)] backdrop-blur-xl backdrop-saturate-150">
            <div className="flex min-h-13 flex-wrap items-center gap-x-3 gap-y-2 px-4 py-2 lg:px-5">
              <h2 ref={titlu} tabIndex={cuAgent ? -1 : undefined} className={cn("font-heading text-2xl lg:text-lg", cuAgent && "outline-none")}>
                {sectiuni.find((s) => s.id === peEcran)?.nume}
              </h2>
              <Stare seara={seara} className="lg:hidden" />
              {comenzi && (
                <div className="order-last flex w-full items-center gap-3 font-mono text-xs text-muted-foreground lg:order-none lg:mx-4 lg:w-auto lg:flex-1">
                  <span>{ora(0)}</span>
                  <div className="relative flex h-5.5 flex-1 items-center">
                    <Silueta puncte={seara.curbe} />
                    <Slider
                      aria-label="Ora din seară"
                      value={timp}
                      min={0}
                      max={SEARA_MIN}
                      step={5}
                      onValueChange={(v) => schimbaCeasul(() => ({ baza: Array.isArray(v) ? v[0] : v }))}
                      className="flex-1 py-2"
                    />
                  </div>
                  <span>{ora(SEARA_MIN)}</span>
                </div>
              )}
              <div className="ml-auto flex items-center gap-2">
                {comenzi && (
                  <>
                    <Button
                      variant="secondary"
                      size="icon-lg"
                      className="size-11 lg:size-8"
                      aria-label={live ? "Pauză" : "Pornește seara"}
                      onClick={() => schimbaCeasul((minut) => (minut >= SEARA_MIN ? { baza: 0, ruleaza: true } : { ruleaza: !live }))}
                    >
                      {live ? <Pause /> : <Play />}
                    </Button>
                    <ContinuousTabs label="Viteza de derulare" tabs={VITEZE} active={String(seara.ceas.viteza)} onChange={(v) => schimbaCeasul(() => ({ viteza: Number(v) }))} />
                  </>
                )}
                <time className="px-1 font-mono text-lg font-medium tabular-nums">{ora(timp)}</time>
                {comenzi && (
                  <Button variant="secondary" size="icon-lg" className="size-11 lg:size-8" aria-label="Reia demo-ul de la început" title="Reia demo-ul de la început" onClick={reiaDemo}>
                    <RotateCcw />
                  </Button>
                )}
                {/* Seara o conduce simulatorul, dar echipa e a panoului: se readuce la început de aici, pe toate dispozitivele. */}
                {admin && legat && (
                  <Button variant="secondary" size="icon-lg" className="size-11 lg:size-8" aria-label="Golește cererile și readu echipa la început" title="Golește cererile și readu echipa la început" onClick={reiaEchipa}>
                    <RotateCcw />
                  </Button>
                )}
              </div>
            </div>
          </header>

          <main className="flex flex-col gap-4 p-4 pb-[calc(5rem+env(safe-area-inset-bottom))] lg:p-5">
            {peEcran === "agent" ? (
              <PaginaAgent decizieAleasa={decizieAleasa} onDecizieAleasa={setDecizieAleasa} onLoc={laLocDecizie} />
            ) : seara.sursa === "cauta" ? (
              <p role="status" className="py-16 text-center text-sm text-muted-foreground">Se caută serverul…</p>
            ) : (
              <>
                {artist !== null && (
                  <div className="flex flex-wrap items-center gap-3 rounded-lg bg-primary/10 px-4 py-2 text-sm ring-1 ring-primary/30">
                    <span>
                      Vezi doar fanii <strong>{ARTISTI[artist].nume}</strong>: cifrele, graficul și zonele îi numără numai pe ei.
                    </span>
                    <Button variant="ghost" size="lg" className="ml-auto" onClick={() => setArtist(null)}>
                      <X /> Arată pe toți
                    </Button>
                  </div>
                )}

                {(peEcran === "acum" || peEcran === "harta") && (
                  <div className="flex flex-col gap-4 xl:grid xl:grid-cols-[minmax(0,1fr)_23rem] xl:items-start">
                    <div className="flex min-w-0 flex-col gap-4">
                      {peEcran === "acum" && <Cifre {...seara.situatie} istoric={seara.istoric} zone={seara.zone} filtrat={artist !== null} />}
                      {cuHarta && (
                        <div ref={cuHartaEl} className="flex min-w-0 flex-col gap-2">
                          {dinDecizie && (
                            <div
                              // Escape oriunde în bară face ce face butonul de închidere, o singură dată.
                              onKeyDown={(e) => {
                                if (e.key !== "Escape" || e.defaultPrevented) return;
                                e.preventDefault();
                                e.stopPropagation();
                                inchideEvidentierea();
                              }}
                              className="flex scroll-mt-40 flex-wrap lg:scroll-mt-20 items-center gap-x-2 gap-y-1 rounded-lg bg-card py-1.5 pr-1.5 pl-3 text-sm ring-1 ring-foreground/8">
                              <p ref={textBara} tabIndex={-1} className="min-w-0 flex-1 outline-none">
                                Decizia de la <time className="font-mono">{dinDecizie.laOra}</time> · <span className="font-medium">{dinDecizie.nume}</span>
                              </p>
                              <Button variant="ghost" size="lg" className="h-11 lg:h-8" onClick={inapoiLaDecizie}>
                                Înapoi la decizie
                              </Button>
                              <Button
                                variant="ghost"
                                size="icon-lg"
                                className="size-11 lg:size-8"
                                aria-label="Închide evidențierea"
                                onClick={inchideEvidentierea}
                              >
                                <X />
                              </Button>
                            </div>
                          )}
                          {cuAgent && <AgentiiPeHarta onAgent={setAgentii} />}
                          {harta}
                          <p className="text-xs text-muted-foreground">
                            {local
                              ? "Simulare locală, fără server: oamenii de pe hartă există doar în acest browser."
                              : "Aceeași hartă ca în Urmărire; doar iPhone-urile echipei au nume."}{" "}
                            Hartă demo, nu planul oficial.
                          </p>
                        </div>
                      )}
                      {/* Lângă hartă, ca sosirile să se vadă odată cu ea. */}
                      {cuHarta && legat && <SeIntampla momente={seara.flux.momente} onAlege={setZonaAleasa} />}
                    </div>
                    {peEcran === "acum" && (
                      // Pe un ecran îngust, ce e de făcut trece înaintea cifrelor.
                      <div className="order-first flex min-w-0 flex-col gap-4 xl:order-none">
                        {admin ? (
                          <Dispecerat seara={seara} personal={personalServer} rezerva={rezerva} onDecizii={laDecizii} />
                        ) : (
                          <Tura seara={seara} tura={tura} onZona={laZona} server={dinServer(personalServer)} />
                        )}
                      </div>
                    )}
                  </div>
                )}

                {peEcran === "seara" && (
                  <div className="flex flex-col gap-4 xl:grid xl:grid-cols-[minmax(0,1.35fr)_minmax(0,1fr)] xl:items-start">
                    <GraficSeara puncte={seara.curbe} acum={timp} artist={artist === null ? null : ARTISTI[artist]} />
                    <Artisti artisti={seara.artisti} timp={timp} ales={artist} onAlege={legat ? undefined : alege} />
                  </div>
                )}

                {peEcran === "zone" && (
                  <>
                    {/* Tabelul cere lățime; pe telefon, angajatul vede aceleași zone ca listă. */}
                    <div className={cn(!admin && "hidden lg:block")}>
                      <TabelZone
                        zone={seara.zone}
                        ales={zonaAleasa}
                        filtrat={artist !== null}
                        server={legat}
                        editabil={admin}
                        personal={seara.personal}
                        onPersonal={(zona, cati) => schimba((s) => ({ personal: { ...s.personal, [zona]: cati } }))}
                        dinServer={dinServer(personalServer)}
                        eticheta={etichetaCalcul(personalServer)}
                      />
                    </div>
                    {!admin && (
                      <div className="lg:hidden">
                        <Zone
                          zone={seara.zone}
                          personal={seara.personal}
                          aMea={tura?.zona ?? ""}
                          aleasa={zonaAleasa}
                          server={legat}
                          onZona={laZona}
                          dinServer={dinServer(personalServer)}
                        />
                      </div>
                    )}
                    <Senzori lista={seara.randuriSenzori} />
                  </>
                )}
              </>
            )}
          </main>
        </div>

        {/* `data-nav-jos`: pe telefon, bara turului demo (components/demo.tsx) se așază deasupra acestei navigații. */}
        <nav
          aria-label="Secțiuni"
          data-nav-jos
          className="fixed inset-x-0 bottom-0 z-30 border-t border-foreground/8 bg-background/85 pb-[env(safe-area-inset-bottom)] backdrop-blur-xl backdrop-saturate-150 lg:hidden"
        >
          <ul className="mx-auto flex max-w-xl">
            {sectiuni.map(({ id, nume, Icon }) => (
              <li key={id} className="flex-1">
                <button
                  type="button"
                  aria-current={sectiune === id ? "page" : undefined}
                  aria-labelledby={id === "agent" ? "agent-nume-fila" : undefined}
                  onClick={() => {
                    setSectiune(id);
                    window.scrollTo({ top: 0 });
                  }}
                  className={cn(
                    "flex h-14 w-full flex-col items-center justify-center gap-0.5 text-xs font-medium outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-inset",
                    sectiune === id ? "text-primary" : "text-muted-foreground",
                  )}
                >
                  <span className="relative">
                    <Icon aria-hidden className="size-6" />
                    {id === "acum" && deFacut > 0 && (
                      <span className="absolute -top-1 -right-3 grid h-4 min-w-4 place-items-center rounded-full bg-destructive px-1 text-xs leading-none font-semibold text-background">
                        {deFacut}
                      </span>
                    )}
                    {id === "agent" && <AsteaptaAccept fel="fila" nume={nume} />}
                  </span>
                  {nume}
                </button>
              </li>
            ))}
          </ul>
        </nav>
      </div>
    </MotionConfig>
  );
}
