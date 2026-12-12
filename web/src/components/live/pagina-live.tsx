"use client";

import NumberFlow from "@number-flow/react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { AnimatePresence, MotionConfig, motion } from "motion/react";
import { BellRing, CircleCheck, CircleDashed, FastForward, FlaskConical, Pause, Play, Radio, Smartphone } from "lucide-react";
import { ContinuousTabs } from "@/components/continuous-tabs";
import { Marca, Vederi } from "@/components/vederi";
import { CENTRE } from "@/components/panou/harta";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { CADRU, PROMENADA, type Punct, ZONE, type ZonaId, zonaLa } from "@/lib/harta";
import { type Estimare, type Marioneta, type Moment, type PunctLive, type Senzor, numeZona, oraLocala, useLive, useMarionete, useOra } from "@/lib/live";
import { type Alegere, ContextSimulator, type Selectie, transformare, useFluxSimulator, useSimulator } from "@/lib/simulator";
import { cn } from "@/lib/utils";
import { Control } from "./control";
import { HartaLive } from "./harta-live";

const AFARA: Punct = [CADRU[0] - 0.002, CADRU[1] - 0.002];
const LEGATURA = { conectare: "Se conectează", live: "Live", pierduta: "Fără legătură, reîncerc" };

/**
 * `parte` e o cifră de bilet sau promenadă: serverul le ascunde pe amândouă când una e mică, deci „ascuns” nu
 * înseamnă acolo „sub 10”.
 */
function Cifra({ titlu, valoare, punct, parte = false }: { titlu: string; valoare?: Estimare; punct?: string; parte?: boolean }) {
  return (
    <div className="min-w-0">
      <dt className="flex items-center gap-1.5 text-sm text-muted-foreground">
        {punct && <i aria-hidden className={cn("size-2 rounded-full", punct)} />}
        {titlu}
      </dt>
      <dd className="font-mono text-3xl font-medium tracking-tight tabular-nums xl:text-4xl">
        {!valoare ? (
          "–"
        ) : valoare.hidden ? (
          parte ? <span className="font-sans text-xl text-muted-foreground xl:text-2xl">prea puțini</span> : "sub 10"
        ) : (
          <NumberFlow value={valoare.people ?? 0} locales="ro-RO" transformTiming={{ duration: 450, easing: "ease-out" }} />
        )}
      </dd>
    </div>
  );
}

const durata = (secunde: number) => {
  const s = Math.max(0, Math.floor(secunde));
  const [ore, minute] = [Math.floor(s / 3600), Math.floor(s / 60) % 60];
  return ore > 0 ? `${ore} h ${String(minute).padStart(2, "0")} min` : `${minute}:${String(s % 60).padStart(2, "0")}`;
};

/**
 * Un loc din zonă, sub cifra ei și puțin altul pentru fiecare telefon, ca două trimise în aceeași zonă să se vadă
 * amândouă. În zonele mici se apropie de mijloc, cât să rămână înăuntru.
 */
function locIn(zona: ZonaId, rand: number): Punct {
  const [lon, lat] = CENTRE.get(zona)!;
  const alaturi = (rand % 2 ? 1 : -1) * Math.ceil(rand / 2);
  const locuri = [1, 0.7, 0.4].map((k): Punct => [lon + alaturi * 0.0004 * k, lat - 0.00024 * k]);
  return locuri.find((loc) => zonaLa(loc) === zona) ?? [lon, lat];
}

const numeLoc = (zona: ZonaId | null) => (zona === null ? "în afara incintei" : zona === PROMENADA ? "promenadă" : numeZona(zona));

/**
 * Cele trei puncte de control, aceleași ca în aplicație: unde l-am pus, unde spune telefonul că este și ce zonă a
 * confirmat serverul. Toate bifate înseamnă că panoul și telefonul arată același lucru.
 */
function PuncteControl({ m, punct }: { m: Marioneta; punct?: PunctLive }) {
  const s = m.statistici;
  const raportat = punct ? zonaLa([punct.lon, punct.lat]) : null;
  // Pe promenadă telefonul nu e în nicio zonă, dar e în incintă.
  const confirmat = !s?.in_venue ? null : (s.current_zone_id ?? PROMENADA);
  const tinta = m.target ? zonaLa([m.target.lon, m.target.lat]) : undefined;
  const aAjuns = tinta === undefined || raportat === tinta;
  const pasi = [
    { nume: "Mutat în", loc: tinta === undefined ? "nemutat" : numeLoc(tinta), gata: tinta !== undefined },
    { nume: "Telefonul spune", loc: numeLoc(raportat), gata: aAjuns },
    { nume: "Confirmat", loc: aAjuns && raportat === confirmat ? numeLoc(confirmat) : "se verifică", gata: aAjuns && raportat === confirmat },
  ];
  return (
    <ol aria-label="Puncte de control" className="grid grid-cols-3 gap-2 rounded-md bg-muted p-2 text-xs">
      {pasi.map((p) => {
        const Icon = p.gata ? CircleCheck : CircleDashed;
        return (
          <li key={p.nume} className="min-w-0">
            <span className="flex items-center gap-1 text-muted-foreground">
              <Icon role="img" aria-label={p.gata ? "gata" : "în lucru"} className={cn("size-3.5 shrink-0", p.gata && "text-lejer")} />
              {p.nume}
            </span>
            <span className="block font-medium break-words">{p.loc}</span>
          </li>
        );
      })}
    </ol>
  );
}

const RASPUNS_NOTIFICARE = {
  trimisa: "Cerută. Apare pe telefon în câteva secunde, cu activarea cea mai apropiată de el.",
  veche: "Serverul nu știe încă să ceară notificări.",
  esuata: "Cererea nu a ajuns la server. Încearcă din nou.",
} as const;

/** Butonul de demo: telefonul primește o notificare despre activarea cea mai apropiată de locul în care se află. */
function Notificare({ id, nume }: { id: string; nume: string }) {
  const [stare, setStare] = useState<keyof typeof RASPUNS_NOTIFICARE | "trimit" | null>(null);
  const cere = async () => {
    setStare("trimit");
    try {
      const r = await fetch(`/api/server/marionete/${id}/notifica`, { method: "POST", headers: { "Content-Type": "application/json" } });
      setStare(r.ok ? "trimisa" : r.status === 404 ? "veche" : "esuata");
    } catch {
      setStare("esuata");
    }
  };
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1 pl-8">
      <Button variant="secondary" className="h-11 gap-1.5 lg:h-8" disabled={stare === "trimit"} onClick={cere} aria-label={`Trimite o notificare de activare pe ${nume}`}>
        <BellRing aria-hidden /> Notificare de activare
      </Button>
      <span role="status" className={cn("text-sm", stare === "veche" || stare === "esuata" ? "text-destructive" : "text-muted-foreground")}>
        {stare && stare !== "trimit" ? RASPUNS_NOTIFICARE[stare] : ""}
      </span>
    </div>
  );
}

/** Un telefon al echipei: unde este și cronometrul fiecărei zone. Al zonei în care se află merge. */
function Telefon({ m, rand, punct, ora, onMuta }: { m: Marioneta; rand: number; punct?: PunctLive; ora: number | null; onMuta: (pct: Punct) => void }) {
  const s = m.statistici;
  const nume = m.label ?? "Telefon demo";
  const trecut = s && ora !== null ? Math.max(0, (ora - Date.parse(s.as_of)) / 1000) : 0;
  return (
    <li className="flex flex-col gap-2 py-3 first:pt-0 last:pb-0">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
        <Smartphone aria-hidden className="size-5 shrink-0" />
        <span className="min-w-0 flex-1">
          <span className="block font-medium">{nume}</span>
          <span className="block text-sm text-muted-foreground">
            {!s ? "loc necunoscut" : !s.in_venue ? "în afara incintei" : s.current_zone_id ? `în ${numeZona(s.current_zone_id)}` : "pe promenadă"}
          </span>
        </span>
        <select
          aria-label={`Mută ${nume} în`}
          value=""
          onChange={(e) => onMuta(e.target.value === "afara" ? AFARA : locIn(e.target.value, rand))}
          className="h-11 rounded-md border border-input bg-background px-2 text-base outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          <option value="" disabled>
            Mută în…
          </option>
          {ZONE.filter((z) => z.capacitate !== null).map((z) => (
            <option key={z.id} value={z.id}>
              {z.nume}
            </option>
          ))}
          <option value="afara">În afara incintei</option>
        </select>
      </div>
      <PuncteControl m={m} punct={punct} />
      <Notificare id={m.device_id} nume={nume} />
      {s && s.zones.length > 0 && (
        <ul className="flex flex-col gap-1 pl-8 text-sm">
          {s.zones.map((z) => {
            const aici = z.zone_id === s.current_zone_id;
            return (
              <li key={z.zone_id} className={cn("flex justify-between gap-3", !aici && "text-muted-foreground")}>
                <span className="truncate">{z.name}</span>
                <span className="font-mono tabular-nums">{durata(z.seconds + (aici ? trecut : 0))}</span>
              </li>
            );
          })}
        </ul>
      )}
    </li>
  );
}

export function SeIntampla({ momente, onAlege }: { momente: Moment[]; onAlege: (z: ZonaId) => void }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>Se întâmplă acum</CardTitle>
        <CardDescription>Sosiri pe zone. Nu știm și nu arătăm cine este.</CardDescription>
      </CardHeader>
      <CardContent>
        {momente.length === 0 ? (
          <p className="text-sm text-muted-foreground">Când cineva intră într-o zonă, apare aici.</p>
        ) : (
          <ul className="flex flex-col">
            <AnimatePresence initial={false}>
              {momente.map((m) => (
                <motion.li
                  key={m.id}
                  layout
                  initial={{ opacity: 0, y: -8 }}
                  animate={{ opacity: 1, y: 0 }}
                  exit={{ opacity: 0, transition: { duration: 0.1 } }}
                  transition={{ duration: 0.25 }}
                >
                  <button
                    type="button"
                    disabled={!m.zona}
                    onClick={() => onAlege(m.zona)}
                    className="flex min-h-11 w-full items-center gap-3 rounded-md px-2 text-left outline-none hover:bg-muted focus-visible:ring-2 focus-visible:ring-ring"
                  >
                    <time className="font-mono text-sm text-muted-foreground tabular-nums">{oraLocala(m.ora)}</time>
                    <span className={cn("flex-1", m.numit && "font-semibold")}>{m.text}</span>
                    {m.numit && (m.zona ? <Smartphone aria-hidden className="size-4" /> : <Radio aria-hidden className="size-4" />)}
                  </button>
                </motion.li>
              ))}
            </AnimatePresence>
          </ul>
        )}
        <p role="status" className="sr-only">
          {momente.find((m) => m.numit)?.text}
        </p>
      </CardContent>
    </Card>
  );
}

/** Intrarea personalului: doar senzorul real numără aici, deci orice trecere este a unui om din fața lui. */
function IntrarePersonal({ senzor }: { senzor?: Senzor }) {
  const viu = senzor?.status === "ok";
  const cuSens = senzor?.total_in !== undefined;
  const inauntru = Math.max(0, (senzor?.total_in ?? 0) - (senzor?.total_out ?? 0));
  return (
    <Card>
      <CardHeader>
        <CardTitle>Intrarea personalului</CardTitle>
        <CardDescription className="flex items-center gap-1.5">
          <i aria-hidden className={cn("size-2 rounded-full", viu ? "bg-lejer motion-safe:animate-pulse" : "bg-aproape-plin")} />
          {viu ? `Senzor ${senzor.virtual ? "simulat" : "real"}, numără acum` : "Fără semnal de la senzor"}
        </CardDescription>
      </CardHeader>
      <CardContent>
        {senzor?.total === undefined ? (
          <p className="text-sm text-muted-foreground">Senzorul nu a trimis încă nimic în seara asta. Trece prin fața lui și vezi cifra aici.</p>
        ) : (
          <div className="flex items-end justify-between gap-4">
            <p>
              <span className="block font-mono text-4xl font-medium tabular-nums">
                <NumberFlow value={cuSens ? inauntru : senzor.total} locales="ro-RO" />
              </span>
              <span className="text-sm text-muted-foreground">{cuSens ? "înăuntru acum" : "treceri"}</span>
            </p>
            <dl className="grid grid-cols-3 gap-4 text-right text-sm">
              {[
                ["Intrați", senzor.total_in],
                ["Ieșiți", senzor.total_out],
                ["Ultimele 5 min", senzor.last_5m],
              ].map(([nume, v]) => (
                <div key={nume} className="flex flex-col justify-end">
                  <dt className="text-muted-foreground">{nume}</dt>
                  <dd className="font-mono text-xl tabular-nums">{v === undefined ? "–" : <NumberFlow value={v as number} locales="ro-RO" />}</dd>
                </div>
              ))}
            </dl>
          </div>
        )}
      </CardContent>
    </Card>
  );
}

const VITEZE = [1, 10, 72, 360].map((v) => ({ id: String(v), label: `${v}×` }));

/** Ceasul serii. Îl conduce simulatorul, deci butoanele apar doar cât este conectat. */
function Timp() {
  const { activa, stare, comanda } = useSimulator();
  if (!activa || !stare) return null;
  const { running, speed, finished } = stare.clock;
  return (
    <div className="flex items-center gap-2">
      <Button
        variant="secondary"
        size="icon-lg"
        className="size-11 rounded-full"
        disabled={finished}
        aria-label={running ? "Pauză" : "Pornește seara"}
        onClick={() => comanda({ cmd: "clock", running: !running })}
      >
        {running ? <Pause /> : <Play />}
      </Button>
      <ContinuousTabs label="Viteza serii" tabs={VITEZE} active={String(speed)} onChange={(v) => comanda({ cmd: "clock", speed: Number(v) })} />
      {!running && !finished && (
        <Button variant="ghost" className="h-11" onClick={() => comanda({ cmd: "step", seconds: 1800 })}>
          <FastForward aria-hidden /> 30 min
        </Button>
      )}
    </div>
  );
}

export function PaginaLive() {
  const simulator = useFluxSimulator();
  return (
    <ContextSimulator value={simulator}>
      <Live />
    </ContextSimulator>
  );
}

function Live() {
  const simulator = useSimulator();
  const { legatura, ceas, puncte, ocupare, senzori, sosiri, plecari, momente } = useLive();
  const { lista, muta } = useMarionete();
  const ora = useOra(ceas);
  const [selectie, setSelectie] = useState<Selectie | null>(null);
  /** Zona de sub telefonul tras chiar acum. */
  const [subTelefon, setSubTelefon] = useState<ZonaId | null>(null);
  const [alegere, setAlegere] = useState<Alegere | null>(null);
  const [vedere, setVedere] = useState("urmarire");
  const [fila, setFila] = useState("public");
  const [nemutat, setNemutat] = useState<string | null>(null);

  const ales = subTelefon ?? (selectie?.fel === "zona" ? selectie.id : null);
  const loc = useMemo(() => simulator.salut && transformare(simulator.salut.map.gates), [simulator.salut]);
  const peHarta = useMemo(
    () => (simulator.stare && loc ? { stare: simulator.stare, personal: simulator.personal, loc } : null),
    [simulator.stare, simulator.personal, loc],
  );
  // Telefoanele reale care nu sunt ale echipei; cele din simulator sunt virtuale.
  const alteReale = puncte.filter((p) => !p.virtual).length;
  const inIncinta = lista.filter((m) => m.statistici?.in_venue).length;

  useEffect(() => {
    if (!alegere) return;
    const renunta = (e: KeyboardEvent) => e.key === "Escape" && setAlegere(null);
    window.addEventListener("keydown", renunta);
    return () => window.removeEventListener("keydown", renunta);
  }, [alegere]);
  /** În control, ce alegi pe hartă se deschide direct în fila lui. */
  const laSelectie = useCallback(
    (s: Selectie | null) => {
      setSelectie(s);
      if (s && vedere === "control") setFila("locuri");
    },
    [vedere],
  );

  const zonaAleasa = ocupare?.zones.find((z) => z.zone_id === ales);

  const laMutare = useCallback(
    async (m: Marioneta, pct: Punct) => {
      const reusit = await muta(m.device_id, pct);
      setNemutat(reusit ? null : (m.label ?? "Telefonul demo"));
      return reusit;
    },
    [muta],
  );

  return (
    <MotionConfig reducedMotion="user">
      <main className="mx-auto flex max-w-[1600px] flex-col gap-4 p-4 lg:p-6">
        <header className="flex flex-wrap items-center gap-x-6 gap-y-3">
          <Marca />
          <Vederi aici="/live" />
          <Badge variant="outline" className="h-7 gap-1.5 px-2.5 text-xs sm:px-3 sm:text-sm">
            {ocupare?.simulated !== false && (
              <>
                <FlaskConical aria-hidden /> Date simulate
              </>
            )}
            <span role="status" className="flex items-center gap-1.5 border-l pl-2 text-muted-foreground first:border-0 first:pl-0">
              <i
                aria-hidden
                className={cn("size-2 rounded-full", legatura === "live" ? "bg-foreground motion-safe:animate-pulse" : "bg-aproape-plin")}
              />
              {legatura === "live" && ceas && !ceas.merge ? "Pauză" : LEGATURA[legatura]}
            </span>
          </Badge>
          <div className="ml-auto flex flex-wrap items-center justify-end gap-x-4 gap-y-2">
            <Timp />
          <time className="font-mono text-3xl font-medium tracking-tight tabular-nums sm:text-4xl">
            {ora === null ? "--:--" : oraLocala(ora)}
          </time>
          {!simulator.activa && ceas && ceas.viteza !== 1 && <span className="font-mono text-sm text-muted-foreground">{ceas.viteza}×</span>}
          </div>
        </header>

        <dl className="grid grid-cols-2 gap-x-6 gap-y-3 sm:grid-cols-4">
          <Cifra titlu="În incintă" valoare={ocupare?.inside.total} />
          <Cifra titlu="Cu bilet" valoare={ocupare?.inside.ticket} punct="bg-bilet" parte />
          <Cifra titlu="Promenadă" valoare={ocupare?.inside.promenade} punct="bg-promenada" parte />
          <Cifra titlu="Au plecat în ultima oră" valoare={ocupare?.departed_last_hour} />
        </dl>

        <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,1fr)_27rem]">
          <div className="flex min-w-0 flex-col gap-2">
            <HartaLive
            puncte={puncte}
            ocupare={ocupare}
            sosiri={sosiri}
            plecari={plecari}
            marionete={lista}
            ales={ales}
            onAlege={setSubTelefon}
            onMuta={laMutare}
            senzori={senzori}
            sim={peHarta}
            selectie={selectie}
            onSelectie={laSelectie}
            alegere={alegere}
          />
            <p className="min-h-10 text-sm text-muted-foreground">
              {zonaAleasa ? (
                <>
                  <strong className="font-medium text-foreground">{zonaAleasa.name}</strong>,{" "}
                  {zonaAleasa.requires_ticket ? "cu bilet" : "acces liber"}. Oameni acum:{" "}
                  {zonaAleasa.people.total.hidden ? "sub 10" : zonaAleasa.people.total.people?.toLocaleString("ro-RO")}
                  {zonaAleasa.load !== undefined && ` din ${zonaAleasa.capacity?.toLocaleString("ro-RO")}`}.
                </>
              ) : (
                `${simulator.activa ? "Pătratele violet sunt angajații. " : ""}Apasă pe o zonă pentru detalii. Hartă demo, nu planul oficial.`
              )}
            </p>
          </div>
          <div className="flex min-w-0 flex-col gap-4">
            <ContinuousTabs
              label="Ce arată coloana"
              tabs={[
                { id: "urmarire", label: "Urmărire" },
                { id: "control", label: "Control" },
              ]}
              active={vedere}
              onChange={(v) => {
                setVedere(v);
                setAlegere(null);
                if (v === "control" && selectie) setFila("locuri");
              }}
            />
            {vedere === "control" ? (
              <Control
                fila={fila}
                onFila={(f) => {
                  setFila(f);
                  // Altfel următorul clic pe hartă ar răspunde unei întrebări din fila părăsită.
                  setAlegere(null);
                }}
                selectie={selectie} onSelectie={setSelectie} onAlege={setAlegere} />
            ) : (
              <>
                <IntrarePersonal senzor={senzori.find((x) => x.access === "staff")} />
            <Card>
              <CardHeader>
                <CardTitle>Telefoanele noastre</CardTitle>
                <CardDescription>
                  {lista.length === 0
                    ? "Trage-le pe hartă. Doar ele au nume."
                    : `${lista.length === 1 ? "Un iPhone conectat" : `${lista.length} iPhone-uri conectate`}, ${inIncinta} în incintă. Trage-le pe hartă.`}
                  {alteReale > 0 && ` Încă ${alteReale} ${alteReale === 1 ? "telefon real" : "telefoane reale"}, fără nume.`}
                </CardDescription>
              </CardHeader>
              <CardContent>
                {nemutat && (
                  <p role="alert" className="mb-3 text-sm text-destructive">
                    {nemutat} nu a putut fi mutat. Încearcă din nou.
                  </p>
                )}
                {lista.length === 0 ? (
                  <p className="text-sm text-muted-foreground">Niciun telefon conectat. Pornește puntea de pe Mac.</p>
                ) : (
                  <ul className="flex flex-col divide-y">
                    {lista.map((m, i) => (
                      <Telefon
                        key={m.device_id}
                        rand={i}
                        m={m}
                        punct={puncte.find((p) => p.puppet_device_id === m.device_id)}
                        ora={ora} onMuta={(pct) => laMutare(m, pct)} />
                    ))}
                  </ul>
                )}
              </CardContent>
            </Card>
                <SeIntampla momente={momente} onAlege={(zona) => setSelectie({ fel: "zona", id: zona })} />
              </>
            )}
          </div>
        </div>
      </main>
    </MotionConfig>
  );
}
