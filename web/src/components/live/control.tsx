"use client";

// Opțiunile simulatorului, în panoul live. Ce se poate face și cu ce limite vine de la simulator (simulator/PROTOCOL.md).
import { useState } from "react";
import { DoorClosed, DoorOpen, MapPin, Minus, Plus, RotateCcw, X } from "lucide-react";
import { ContinuousTabs } from "@/components/continuous-tabs";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { PORTI, ZONE } from "@/lib/harta";
import { numeZona } from "@/lib/live";
import { type Alegere, type Camp, type FelProvocare, type Loc, type Selectie, useSimulator } from "@/lib/simulator";
import { cn } from "@/lib/utils";
import { CAMP, Comutator, Lista, Reglaj, Sectiune } from "./piese";

const ZONE_OPTIUNI = ZONE.filter((z) => z.capacitate !== null).map((z) => ({ value: z.id, label: z.nume }));
const INTRARI = PORTI.filter((g) => !g.personal);
const COMPLEX = INTRARI.filter((g) => g.zona === "perimetru").map((g) => ({ value: g.id, label: g.nume }));
const numePoarta = (id: string) => PORTI.find((g) => g.id === id)?.nume ?? id;
const oameni = (n: number) => n.toLocaleString("ro-RO");

type Alege = (a: Alegere | null) => void;

/** Alege un loc pe hartă sau arată ce s-a ales. Trimite fie o zonă, fie o poartă, fie un punct. */
function AlegeLoc({ loc, ce, onAlege, onLoc }: { loc: Loc | null; ce: string; onAlege: Alege; onLoc: (l: Loc) => void }) {
  const text = !loc ? "Alege pe hartă" : loc.gate ? numePoarta(loc.gate) : loc.zone ? numeZona(loc.zone) : "Punctul ales pe hartă";
  return (
    <Button
      variant="secondary"
      className="h-11 w-full justify-start"
      onClick={() => onAlege({ ce, gata: (l) => (onLoc(l), onAlege(null)) })}
    >
      <MapPin aria-hidden /> {text}
    </Button>
  );
}
/** Simulatorul primește exact unul dintre cele trei feluri de loc. */
const unLoc = (l: Loc) => (l.gate ? { gate: l.gate } : l.zone ? { zone: l.zone } : { at: l.at });

// --- Public ---

function Public({ onAlege }: { onAlege: Alege }) {
  const { stare, salut, comanda } = useSimulator();
  const [cati, setCati] = useState(300);
  const [bilet, setBilet] = useState(70);
  const [minute, setMinute] = useState(5);
  const [unde, setUnde] = useState<Loc>({ gate: "poarta-vest" });
  const [artist, setArtist] = useState("");
  const [intarziere, setIntarziere] = useState(15);
  if (!stare || !salut) return null;
  const { totals, incidents } = stare;
  return (
    <>
      <p className="text-sm text-muted-foreground">
        {oameni(totals.approaching)} pe drum, {oameni(totals.queued)} la coadă, {oameni(totals.inside)} înăuntru, {oameni(totals.departed)} plecați.
        Acum cântă {stare.now_playing?.name ?? "nimeni"}
        {stare.next_up && `, urmează ${stare.next_up.name}`}.
      </p>
      <Comutator
        nume="Oamenii vin după scenariu"
        nota={stare.mode === "auto" ? "Sosirile și incidentele curg singure" : `Manual: ${oameni(totals.held)} așteaptă`}
        pornit={stare.mode === "auto"}
        onSchimba={(v) => comanda({ cmd: "mode", mode: v ? "auto" : "manual" })}
      />
      <Sectiune titlu="Trimite un val de oameni" deschisa>
        <Reglaj nume="Câți" valoare={cati} min={10} max={3000} pas={10} onSchimba={setCati} />
        <Reglaj nume="Cu bilet" valoare={bilet} min={0} max={100} pas={5} unitate="%" onSchimba={setBilet} />
        <Reglaj nume="Sosesc în" valoare={minute} min={0} max={30} unitate="min" onSchimba={setMinute} />
        <AlegeLoc loc={unde} ce="unde apar oamenii" onAlege={onAlege} onLoc={setUnde} />
        <Button
          className="h-11"
          // Fără loc, simulatorul ar alege singur o poartă.
          disabled={!unde.gate && !unde.at}
          onClick={() =>
            comanda({
              cmd: "wave", count: cati, ticket_share: bilet / 100, spread_s: minute * 60,
              // O poartă îi trece prin coadă; orice alt loc îi pune direct acolo.
              // Trimiși într-o zonă, rămân acolo o vreme; altfel ar pleca imediat după propriul plan.
              ...(unde.gate ? { gate: unde.gate } : { at: unde.at, ...(unde.zone && unde.zone !== "perimetru" && { dest: unde.zone }) }),
            })
          }
        >
          Trimite {oameni(cati)} de oameni
        </Button>
      </Sectiune>
      <Sectiune titlu="Incidente" nota={incidents.length || undefined}>
        {incidents.map((i) => (
          <div key={i.id} className="flex items-center gap-2 rounded-md bg-muted px-3 py-1 text-sm">
            <span className="flex-1">{i.label}</span>
            <Button variant="ghost" size="icon-lg" aria-label={`Încheie: ${i.label}`} onClick={() => comanda({ cmd: "incident", kind: "clear", id: i.id })}>
              <X />
            </Button>
          </div>
        ))}
        <Reglaj nume="Durată" valoare={intarziere} min={1} max={60} unitate="min" onSchimba={setIntarziere} />
        <div className="grid grid-cols-2 gap-2">
          <Button variant="secondary" className="h-11" onClick={() => comanda({ cmd: "incident", kind: "network_outage", duration_s: intarziere * 60 })}>
            Cade rețeaua
          </Button>
          <Button variant="secondary" className="h-11" onClick={() => comanda({ cmd: "incident", kind: "arrival_delay", delay_s: intarziere * 60 })}>
            Trafic pe drum
          </Button>
        </div>
        <div className="flex items-end gap-2">
          <Lista
            nume="Artist întârziat"
            valoare={artist}
            optiuni={[{ value: "", label: "Alege artistul" }, ...salut.lineup.map((p) => ({ value: p.performance_id, label: p.name }))]}
            onSchimba={setArtist}
          />
          <Button
            variant="secondary"
            className="h-11"
            disabled={!artist}
            onClick={() => comanda({ cmd: "incident", kind: "artist_delay", performance_id: artist, delay_s: intarziere * 60 })}
          >
            Întârzie
          </Button>
        </div>
      </Sectiune>
    </>
  );
}

// --- Locuri: porți, zone, alei ---

function Poarta({ id }: { id: string }) {
  const { stare, comanda } = useSimulator();
  const g = stare?.gates.find((x) => x.id === id);
  if (!g) return <p className="text-sm text-muted-foreground">Intrarea personalului are doar senzorul real. Simularea nu trimite pe nimeni aici.</p>;
  return (
    <div className="flex flex-col gap-2">
      <p className="text-sm text-muted-foreground">
        {oameni(g.in_total)} intrați, {oameni(g.out_total)} ieșiți. Coadă {g.queue}
        {g.queue > 0 && `, cam ${Math.max(1, Math.round(g.wait_s / 60))} min`}. {g.lanes} culoare, din care {g.staff} cu personal trimis.
      </p>
      <div className="flex gap-2">
        <Button variant={g.open ? "secondary" : "default"} className="h-11 flex-1" onClick={() => comanda({ cmd: "gate", id, open: !g.open })}>
          {g.open ? <DoorClosed aria-hidden /> : <DoorOpen aria-hidden />} {g.open ? "Închide" : "Deschide"}
        </Button>
        <Button variant="secondary" size="icon-lg" className="size-11" aria-label="Un culoar mai puțin" disabled={g.base_lanes <= 1} onClick={() => comanda({ cmd: "gate", id, lanes: g.base_lanes - 1 })}>
          <Minus />
        </Button>
        <Button variant="secondary" size="icon-lg" className="size-11" aria-label="Un culoar în plus" disabled={g.base_lanes >= 40} onClick={() => comanda({ cmd: "gate", id, lanes: g.base_lanes + 1 })}>
          <Plus />
        </Button>
      </div>
    </div>
  );
}

function Zona({ id }: { id: string }) {
  const { stare, comanda } = useSimulator();
  const z = stare?.zones.find((x) => x.id === id);
  if (!z) return null;
  return (
    <div className="flex flex-col gap-2">
      <p className="text-sm text-muted-foreground">
        În simulare sunt {oameni(z.people)} oameni. În ultimele 5 minute au intrat {z.in_5m} și au ieșit {z.out_5m}.
      </p>
      <Reglaj nume="Cât de mult atrage" valoare={z.pull} min={0} max={5} pas={0.1} unitate="×" onSchimba={(v) => comanda({ cmd: "zone", id, pull: v })} />
      <Reglaj nume="Capacitate" valoare={z.capacity} min={0} max={Math.max(5000, z.capacity)} pas={50} unitate="oameni" onSchimba={(v) => comanda({ cmd: "zone", id, capacity: v })} />
      <div className="grid grid-cols-2 gap-2">
        <Button variant={z.closed ? "default" : "secondary"} className="h-11" onClick={() => comanda({ cmd: "zone", id, closed: !z.closed })}>
          {z.closed ? "Deschide zona" : "Închide zona"}
        </Button>
        <Button variant="secondary" className="h-11" onClick={() => comanda({ cmd: "incident", kind: "evacuate", zone_id: id })}>
          Evacuează
        </Button>
      </div>
      <label className="flex flex-col gap-1 text-sm">
        Trimite-i pe cei de aici în
        <select
          value=""
          className={CAMP}
          onChange={(e) =>
            comanda({
              cmd: "direct", target: { zone: id },
              ...(e.target.value === "afara" ? { action: "leave" } : e.target.value === "liberi" ? { action: "release" } : { action: "goto", zone: e.target.value }),
            })
          }
        >
          <option value="" disabled>
            Alege locul
          </option>
          {ZONE_OPTIUNI.filter((o) => o.value !== id).map((o) => (
            <option key={o.value} value={o.value}>
              {o.label}
            </option>
          ))}
          <option value="afara">Spre ieșire</option>
          <option value="liberi">Unde vor ei</option>
        </select>
      </label>
    </div>
  );
}

function Alee({ id }: { id: string }) {
  const { stare, comanda } = useSimulator();
  const a = stare?.paths.find((x) => x.id === id);
  if (!a) return null;
  return (
    <div className="flex flex-col gap-2">
      <p className="text-sm text-muted-foreground">Merg pe ea {a.n} oameni.</p>
      <Button variant={a.closed ? "default" : "secondary"} className="h-11" onClick={() => comanda({ cmd: "path", id, closed: !a.closed })}>
        {a.closed ? "Deschide aleea" : "Închide aleea"}
      </Button>
    </div>
  );
}

function Locuri({ selectie, onSelectie }: { selectie: Selectie | null; onSelectie: (s: Selectie | null) => void }) {
  const { stare } = useSimulator();
  if (!stare) return null;
  const nume = !selectie ? "" : selectie.fel === "poarta" ? numePoarta(selectie.id) : selectie.fel === "zona" ? numeZona(selectie.id) : "Alee";
  const inchise = [
    ...stare.gates.filter((g) => !g.open).map((g) => ({ fel: "poarta" as const, id: g.id, nume: numePoarta(g.id) })),
    ...stare.zones.filter((z) => z.closed).map((z) => ({ fel: "zona" as const, id: z.id, nume: numeZona(z.id) })),
    ...stare.paths.filter((p) => p.closed).map((p) => ({ fel: "alee" as const, id: p.id, nume: "O alee" })),
  ];
  return (
    <>
      {selectie ? (
        <section aria-label={nume} className="flex flex-col gap-2">
          <div className="flex items-center gap-2">
            <h3 className="flex-1 text-lg font-semibold">{nume}</h3>
            <Button variant="ghost" size="icon-lg" aria-label="Renunță la selecție" onClick={() => onSelectie(null)}>
              <X />
            </Button>
          </div>
          {selectie.fel === "poarta" ? <Poarta id={selectie.id} /> : selectie.fel === "zona" ? <Zona key={selectie.id} id={selectie.id} /> : <Alee id={selectie.id} />}
        </section>
      ) : (
        <p className="text-sm text-muted-foreground">Apasă pe hartă pe o zonă, pe o intrare sau pe o alee, sau alege din listă.</p>
      )}
      {inchise.length > 0 && (
        <p className="text-sm">
          Închise acum:{" "}
          {inchise.map((i, n) => (
            <span key={i.id}>
              {n > 0 && ", "}
              <button type="button" className="underline underline-offset-4" onClick={() => onSelectie({ fel: i.fel, id: i.id })}>
                {i.nume}
              </button>
            </span>
          ))}
        </p>
      )}
      <ul className="flex flex-col">
        {[
          ...stare.gates.map((g) => ({ fel: "poarta" as const, id: g.id, nume: numePoarta(g.id), cati: g.queue > 0 ? `coadă ${g.queue}` : "fără coadă" })),
          ...stare.zones.map((z) => ({ fel: "zona" as const, id: z.id, nume: numeZona(z.id), cati: `${oameni(z.people)} oameni` })),
        ].map((r) => (
          <li key={r.id}>
            <button
              type="button"
              aria-pressed={selectie?.id === r.id}
              onClick={() => onSelectie(selectie?.id === r.id ? null : { fel: r.fel, id: r.id })}
              className={cn(
                "flex min-h-11 w-full items-center justify-between gap-3 rounded-md px-2 text-left text-sm outline-none hover:bg-muted focus-visible:ring-2 focus-visible:ring-ring",
                selectie?.id === r.id && "bg-muted",
              )}
            >
              <span>{r.nume}</span>
              <span className="font-mono text-muted-foreground tabular-nums">{r.cati}</span>
            </button>
          </li>
        ))}
      </ul>
    </>
  );
}

// --- Personal ---

const STARI = { post: "la post", moving: "pe drum", patrol: "patrulează", responding: "merge la incident", working: "la incident" };

function Personal({ onAlege }: { onAlege: Alege }) {
  const { stare, salut, setari, comanda } = useSimulator();
  const [rol, setRol] = useState("securitate");
  const s = stare?.staffing;
  if (!s || !salut) return <p className="text-sm text-muted-foreground">Simulatorul nu trimite date despre personal.</p>;
  const lipsa = s.needs.filter((n) => n.shortfall > 0);
  return (
    <>
      <Comutator
        nume="Dispecer automat"
        nota={setari.dispatcher ? "Mută singur oamenii unde e nevoie" : "Tu hotărăști cine merge unde"}
        pornit={setari.dispatcher === true}
        onSchimba={(v) => comanda({ cmd: "set", key: "dispatcher", value: v })}
      />
      <dl className="grid grid-cols-3 gap-2 text-sm">
        {[
          ["Nevoi acoperite", `${Math.round(s.score.coverage * 100)}%`],
          ["Lipsesc", s.score.staff_shortfall],
          ["Cea mai lungă coadă", `${Math.round(s.score.max_gate_wait_s / 60)} min`],
        ].map(([nume, v]) => (
          <div key={nume} className="flex flex-col justify-between">
            <dt className="text-muted-foreground">{nume}</dt>
            <dd className="font-mono text-xl tabular-nums">{v}</dd>
          </div>
        ))}
      </dl>
      {lipsa.length > 0 && (
        <ul className="flex flex-col gap-1">
          {lipsa.slice(0, 4).map((n) => (
            <li key={n.id} className="rounded-md bg-muted px-3 py-2 text-sm">
              <span className="font-medium">{n.label}</span>
              <span className="block text-muted-foreground">
                lipsesc {n.shortfall} din {n.required}; {n.detail}
              </span>
            </li>
          ))}
        </ul>
      )}
      <Sectiune titlu="Adaugă personal">
        <div className="flex items-end gap-2">
          <Lista nume="Rol" valoare={rol} optiuni={salut.staff_roles.map((r) => ({ value: r.id, label: r.name }))} onSchimba={setRol} />
          <Button
            variant="secondary"
            className="h-11"
            onClick={() =>
              onAlege({
                ce: "unde vine omul nou",
                gata: (l) => {
                  comanda({ cmd: "staff", action: "add", role: rol, count: 1, ...unLoc(l) });
                  onAlege(null);
                },
              })
            }
          >
            <MapPin aria-hidden /> Alege locul
          </Button>
        </div>
      </Sectiune>
      <Sectiune titlu="Toată echipa" nota={s.staff.length}>
        <ul className="flex max-h-80 flex-col overflow-y-auto">
          {s.staff.map((o) => (
            <li key={o.id} className="flex items-center gap-2 border-b py-1 text-sm last:border-0">
              <span className="min-w-0 flex-1">
                <span className="block font-medium">
                  {o.label} {o.pinned && <span className="font-normal text-muted-foreground">(trimis de tine)</span>}
                </span>
                <span className="block truncate text-muted-foreground" title={o.task}>
                  {STARI[o.state]}
                  {o.eta_s !== null && `, ajunge în ${Math.max(1, Math.round(o.eta_s / 60))} min`}
                </span>
              </span>
              {o.pinned && (
                <Button variant="ghost" className="h-11" onClick={() => comanda({ cmd: "staff", action: "release", ids: [o.id] })}>
                  Eliberează
                </Button>
              )}
              <Button
                variant="secondary"
                size="icon-lg"
                className="size-11"
                aria-label={`Trimite ${o.label} pe hartă`}
                onClick={() =>
                  onAlege({
                    ce: `unde merge ${o.label}`,
                    gata: (l) => {
                      comanda({ cmd: "staff", action: "dispatch", ids: [o.id], ...unLoc(l) });
                      onAlege(null);
                    },
                  })
                }
              >
                <MapPin />
              </Button>
            </li>
          ))}
        </ul>
      </Sectiune>
      <Sectiune titlu="Ce a hotărât dispecerul" nota={s.decisions.length || undefined}>
        {s.decisions.length === 0 && <p className="text-sm text-muted-foreground">Încă nimic.</p>}
        <ul className="flex flex-col gap-2 text-sm">
          {s.decisions.slice(-6).reverse().map((d) => (
            <li key={d.seq}>{d.text}</li>
          ))}
        </ul>
      </Sectiune>
    </>
  );
}

// --- Provocări ---

function CampProvocare({ camp, valoare, onSchimba, onAlege }: { camp: Camp; valoare: unknown; onSchimba: (v: unknown) => void; onAlege: Alege }) {
  switch (camp.type) {
    case "number":
      return (
        <Reglaj
          nume={camp.label} valoare={Number(valoare ?? camp.min ?? 0)} min={camp.min ?? 0} max={camp.max ?? 100} pas={camp.step} unitate={camp.unit}
          onSchimba={onSchimba}
        />
      );
    case "bool":
      return <Comutator nume={camp.label} pornit={valoare === true} onSchimba={onSchimba} />;
    case "place":
      return <AlegeLoc loc={(valoare as Loc) ?? null} ce={camp.label.toLowerCase()} onAlege={onAlege} onLoc={onSchimba} />;
    default: {
      const optiuni =
        camp.type === "zone" ? ZONE_OPTIUNI : camp.type === "gate" ? (camp.site_only ? COMPLEX : INTRARI.map((g) => ({ value: g.id, label: g.nume }))) : (camp.options ?? []);
      return <Lista nume={camp.label} valoare={String(valoare ?? optiuni[0]?.value ?? "")} optiuni={optiuni} onSchimba={onSchimba} />;
    }
  }
}

function FormularProvocare({ fel, onAlege }: { fel: FelProvocare; onAlege: Alege }) {
  const { comanda } = useSimulator();
  const [valori, setValori] = useState<Record<string, unknown>>(() =>
    Object.fromEntries(
      fel.fields.map((c) => [
        c.key,
        c.default ?? (c.type === "zone" ? ZONE_OPTIUNI[0].value : c.type === "gate" ? COMPLEX[0].value : c.type === "select" ? c.options?.[0]?.value : undefined),
      ]),
    ),
  );
  const lipseste = fel.fields.some((c) => c.required && valori[c.key] === undefined);
  return (
    <Sectiune titlu={fel.label}>
      <p className="text-sm text-muted-foreground">{fel.description}</p>
      {fel.fields.map((c) => (
        <CampProvocare key={c.key} camp={c} valoare={valori[c.key]} onAlege={onAlege} onSchimba={(v) => setValori((x) => ({ ...x, [c.key]: v }))} />
      ))}
      <Button
        className="h-11"
        disabled={lipseste}
        onClick={() => {
          const campuri: Record<string, unknown> = {};
          for (const c of fel.fields) Object.assign(campuri, c.type === "place" ? unLoc(valori[c.key] as Loc) : { [c.key]: valori[c.key] });
          comanda({ cmd: "challenge", kind: fel.kind, ...campuri });
        }}
      >
        {lipseste ? "Alege întâi locul" : "Pornește"}
      </Button>
    </Sectiune>
  );
}

const STARI_PROVOCARE = { open: "nimeni trimis", responding: "ajutor pe drum", working: "se lucrează", resolved: "rezolvată", failed: "pierdută" };

function Provocari({ onAlege }: { onAlege: Alege }) {
  const { stare, salut, setari, comanda } = useSimulator();
  if (!salut?.challenges) return <p className="text-sm text-muted-foreground">Simulatorul nu are provocări.</p>;
  const lista = stare?.challenges ?? [];
  return (
    <>
      {setari.dispatcher !== true && (
        <p className="text-sm text-muted-foreground">
          Dispecerul automat e oprit, deci nu răspunde nimeni singur. Îl pornești din fila Personal.
        </p>
      )}
      {lista.length > 0 && (
        <ul className="flex flex-col gap-2">
          {lista.map((p) => {
            const gata = p.state === "resolved" || p.state === "failed";
            return (
              <li key={p.id} className="flex items-start gap-2 rounded-md bg-muted px-3 py-2 text-sm">
                <span className="min-w-0 flex-1">
                  <span className="block font-medium">
                    {p.label}: {STARI_PROVOCARE[p.state]}
                  </span>
                  <span className="block text-muted-foreground">{p.text}</span>
                  {p.state === "working" && (
                    <span aria-hidden className="mt-1.5 block h-1.5 overflow-hidden rounded-full bg-background">
                      <span className="block h-full rounded-full bg-foreground transition-[width]" style={{ width: `${p.progress * 100}%` }} />
                    </span>
                  )}
                </span>
                {!gata && (
                  <Button variant="ghost" size="icon-lg" aria-label={`Închide: ${p.label}`} onClick={() => comanda({ cmd: "challenge_clear", id: p.id })}>
                    <X />
                  </Button>
                )}
              </li>
            );
          })}
        </ul>
      )}
      <div>
        {salut.challenges.map((f) => (
          <FormularProvocare key={f.kind} fel={f} onAlege={onAlege} />
        ))}
      </div>
    </>
  );
}

// --- Setări ---

function Setari() {
  const { salut, setari, comanda, jurnal } = useSimulator();
  const [scenariu, setScenariu] = useState<string | null>(null);
  const [noi, setNoi] = useState<Record<string, unknown>>({});
  const [sigur, setSigur] = useState(false);
  if (!salut) return null;
  const grupuri = Map.groupBy(salut.settings.filter((x) => x.live && x.key !== "dispatcher"), (x) => x.group);
  const laRepornire = salut.settings.filter((x) => !x.live);
  const ales = scenariu ?? salut.scenario;
  const reglaj = (x: (typeof salut.settings)[number], valoare: number | boolean | string, onSchimba: (v: number | boolean | string) => void) =>
    x.type === "bool" ? (
      <Comutator key={x.key} nume={x.label} nota={x.help} pornit={valoare === true} onSchimba={onSchimba} />
    ) : x.type === "select" ? (
      <Lista key={x.key} nume={x.label} valoare={String(valoare)} optiuni={x.options ?? []} onSchimba={onSchimba} />
    ) : (
      <Reglaj key={x.key} nume={x.label} nota={x.help} valoare={Number(valoare)} min={x.min ?? 0} max={x.max ?? 100} pas={x.step} unitate={x.unit} onSchimba={onSchimba} />
    );
  return (
    <>
      <Sectiune titlu="Seara" deschisa>
        <Lista
          nume="Scenariu"
          valoare={ales}
          optiuni={salut.scenarios.map((x) => ({ value: x.id, label: x.name }))}
          onSchimba={(v) => {
            setScenariu(v);
            setNoi({});
          }}
        />
        <p className="text-sm text-muted-foreground">{salut.scenarios.find((x) => x.id === ales)?.description}</p>
        {laRepornire.length > 0 && (
          <Sectiune titlu="Câți oameni și cum sunt" nota={Object.keys(noi).length > 0 ? "schimbat" : undefined}>
            {laRepornire.map((x) => reglaj(x, (noi[x.key] as number) ?? setari[x.key], (v) => setNoi((n) => ({ ...n, [x.key]: v }))))}
          </Sectiune>
        )}
        {sigur ? (
          <div className="flex flex-col gap-2 rounded-md bg-muted p-3 text-sm">
            <p>Seara pornește de la 17:00 și cifrele de până acum se șterg. iPhone-urile rămân și își anunță din nou locul.</p>
            <div className="grid grid-cols-2 gap-2">
              <Button variant="secondary" className="h-11" onClick={() => setSigur(false)}>
                Renunță
              </Button>
              <Button
                variant="destructive"
                className="h-11"
                onClick={() => {
                  comanda({ cmd: "restart", scenario: ales, settings: noi });
                  setSigur(false);
                  setNoi({});
                }}
              >
                Pornește din nou
              </Button>
            </div>
          </div>
        ) : (
          <Button variant="secondary" className="h-11" onClick={() => setSigur(true)}>
            <RotateCcw aria-hidden /> Ia seara de la capăt
          </Button>
        )}
      </Sectiune>
      {[...grupuri].map(([grup, lista]) => (
        <Sectiune key={grup} titlu={grup}>
          {lista.map((x) => reglaj(x, setari[x.key], (v) => comanda({ cmd: "set", key: x.key, value: v })))}
        </Sectiune>
      ))}
      <Sectiune titlu="Jurnal" nota={jurnal.length || undefined}>
        <ul className="flex max-h-72 flex-col gap-1.5 overflow-y-auto text-sm">
          {jurnal.toReversed().map((i) => (
            <li key={i.seq} className={cn(i.level === "info" ? "text-muted-foreground" : "text-foreground")}>
              {i.text}
            </li>
          ))}
        </ul>
      </Sectiune>
    </>
  );
}

// --- Panoul ---

const FILE = [
  { id: "public", label: "Public" },
  { id: "locuri", label: "Locuri" },
  { id: "personal", label: "Personal" },
  { id: "provocari", label: "Provocări" },
  { id: "setari", label: "Setări" },
];

export function Control({
  fila, onFila, selectie, onSelectie, onAlege,
}: {
  fila: string; onFila: (f: string) => void; selectie: Selectie | null; onSelectie: (s: Selectie | null) => void; onAlege: Alege;
}) {
  const { activa, refuz, inchideRefuz, pinGresit, punePin } = useSimulator();
  const [pin, setPin] = useState("");
  return (
    <Card>
      <CardContent className="flex flex-col gap-4">
        <div className="overflow-x-auto [&_button]:flex-1 [&_button]:px-1.5 [&>div]:w-max [&>div]:min-w-full">
          <ContinuousTabs label="Ce conduci" tabs={FILE} active={fila} onChange={onFila} />
        </div>
        {pinGresit && (
          <form
            className="flex items-end gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              punePin(pin);
            }}
          >
            <label className="flex flex-1 flex-col gap-1 text-sm">
              PIN-ul operatorului, apoi repetă comanda
              <input type="password" autoComplete="off" autoCapitalize="none" spellCheck={false} value={pin} onChange={(e) => setPin(e.target.value)} className={CAMP} />
            </label>
            <Button type="submit" className="h-11">
              Salvează
            </Button>
          </form>
        )}
        {refuz && !pinGresit && (
          <div role="alert" className="flex items-center gap-2 rounded-md bg-destructive/15 px-3 text-sm">
            <span className="flex-1 py-2">{refuz}</span>
            <Button variant="ghost" size="icon-lg" aria-label="Închide mesajul" onClick={inchideRefuz}>
              <X />
            </Button>
          </div>
        )}
        {!activa ? (
          <p className="text-sm text-muted-foreground">
            Simulatorul nu este pornit. Harta arată în continuare ce vine de la telefoane și de la senzori.
          </p>
        ) : fila === "public" ? (
          <Public onAlege={onAlege} />
        ) : fila === "locuri" ? (
          <Locuri selectie={selectie} onSelectie={onSelectie} />
        ) : fila === "personal" ? (
          <Personal onAlege={onAlege} />
        ) : fila === "provocari" ? (
          <Provocari onAlege={onAlege} />
        ) : (
          <Setari />
        )}
      </CardContent>
    </Card>
  );
}
