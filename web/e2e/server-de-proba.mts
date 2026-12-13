// Serverul de probă pentru testul de fum al paginii de supraveghere (`fum-agent.mjs`). Răspunde doar la ce cere panoul
// cu `AGENT_UI=1` (rutele din `src/app/api/server/agent`, `/api/server`, `/api/server/live`, `/api/server/inele`);
// restul primește 404, ca un backend care nu are încă endpoint-ul. Ține o stare mică: modul agentului, deciziile cu
// reviziile lor și regulile, și numără apelurile pe endpoint.
//
// Ca să nu se depărteze de contract, fiecare corp trimis are tipul din `src/lib/api/schema.d.ts` (generat din
// `contracts/openapi.yaml` cu `npm run api`): `npx tsc --noEmit` pică dacă un corp, o cale sau o metodă nu mai sunt în
// contract. Mesajele fluxului live urmează tabelul din descrierea `streamLive`.
import http from "node:http";
import { randomUUID } from "node:crypto";
import type { AddressInfo } from "node:net";
import type { components, paths } from "../src/lib/api/schema";

type S = components["schemas"];
type Metoda = "get" | "put" | "post" | "delete";
/** Corpul răspunsului 200 al unei operații din contract; `never` dacă operația nu există. */
type Corp200<P extends keyof paths, M extends Metoda> = paths[P][M] extends { responses: { 200: { content: { "application/json": infer T } } } } ? T : never;
type MesajLive = { clock: S["Clock"]; agent: S["AgentState"]; decision: S["Decision"]; operations_updated: S["OperationsUpdated"] };

const EV = "beach-please-2025";
const E = `/v1/events/${EV}`;
const iso = (ms: number) => new Date(ms).toISOString().replace(/\.\d{3}Z$/, "Z");
/** Seara de probă: 21:30 la București, ceasul merge cu viteza 1. */
const PORNIRE_SEARA = Date.parse("2025-07-12T18:30:00Z");

const VEST: S["Place"] = { kind: "gate", id: "poarta-vest", name: "Acces rapid Vest" };

export type Apel = { metoda: string; cale: string; cheie: string; cuToken: boolean; corp: string };

export function creeazaServerDeProba({ token, intarziereMs = 400 }: { token: string; intarziereMs?: number }) {
  const pornitLa = Date.now();
  const acumSeara = () => PORNIRE_SEARA + (Date.now() - pornitLa);
  let revizie = 100;
  let mod: S["AgentMode"] = "supervised";
  const decizii: S["Decision"][] = [];
  const reguli: S["Policy"][] = [
    { id: "91c4e8d2-3a5b-4c6d-8e7f-0a1b2c3d4e5f", text: "Nu lăsa punctul medical sub doi oameni.", source: "human", created_at: "2026-12-13T09:02:11Z" },
  ];
  const apeluri: Apel[] = [];
  const clienti = new Set<http.ServerResponse>();
  let numar = 0;

  const ceas = (): Corp200<"/v1/clock", "get"> => ({
    mode: "simulated",
    running: true,
    speed: 1,
    now: iso(acumSeara()),
    wall_now: iso(Date.now()),
    anchor_event: iso(PORNIRE_SEARA),
    anchor_wall: iso(pornitLa),
  });
  const stareAgent = (): Corp200<"/v1/events/{event_id}/agent/mode", "get"> => ({
    event_id: EV,
    mode: mod,
    status: mod === "off" ? "off" : "running",
    available: true,
    model: "claude-opus-5-5",
    updated_at: iso(Date.now()),
  });
  /** Inelele de distanță și, cu zone de apropiere în hartă, publicul pe drum spre fiecare intrare (`gates`). */
  const inele = (): Corp200<"/v1/events/{event_id}/approach-rings", "get"> => ({
    event_id: EV,
    evening: "2025-07-12",
    as_of: iso(acumSeara()),
    simulated: true,
    rings: [5000, 4000, 3000, 2000, 1000].map((distance_m, i) => ({
      distance_m,
      on_the_way: { hidden: false, people: 40 + 35 * i, devices: 8 + 7 * i },
      arriving_15m: { hidden: false, people: i < 3 ? 0 : 25 * i, devices: i < 3 ? 0 : 5 * i },
    })),
    gates: [
      { gate_id: "poarta-vest", name: "Acces rapid Vest", on_the_way: { hidden: false, people: 95, devices: 19 } },
      { gate_id: "poarta-est", on_the_way: { hidden: false, people: 101, devices: 21 } },
    ],
    puppets: [],
  });
  const lista = (dupa: number | null, limita: number): Corp200<"/v1/events/{event_id}/agent/decisions", "get"> => {
    const alese =
      dupa === null
        ? [...decizii].sort((a, b) => Date.parse(b.decided_at) - Date.parse(a.decided_at)).slice(0, limita)
        : decizii.filter((d) => d.revision > dupa).sort((a, b) => a.revision - b.revision).slice(0, limita);
    const r = dupa === null ? Math.max(revizie, 0) : alese.length > 0 ? alese[alese.length - 1].revision : dupa;
    return { event_id: EV, as_of: iso(acumSeara()), simulated: true, revision: r, decisions: alese };
  };
  const listaReguli = (): Corp200<"/v1/events/{event_id}/agent/policies", "get"> => ({ event_id: EV, policies: reguli });
  const necesar = (): Corp200<"/v1/events/{event_id}/gate-staffing", "get"> => ({
    event_id: EV,
    as_of: iso(acumSeara()),
    simulated: true,
    horizon_seconds: 900,
    arrivals_source: "entry_share",
    operations_status: "ok",
    operations_as_of: iso(acumSeara()),
    target_wait_seconds: 120,
    lane_rate_per_minute: 25,
    min_staff: 1,
    max_staff: 12,
    gates: [
      {
        gate_id: "poarta-vest",
        name: "Acces rapid Vest",
        zone_id: "perimetru",
        open: true,
        arriving_15m: { hidden: false, people: 1612, devices: 322 },
        arrival_share: 0.89,
        entries_5m: 310,
        queue: 180,
        wait_seconds: 144,
        lanes: 3,
        base_lanes: 2,
        lanes_needed: 5,
        staff_needed: 3,
        staff_present: 1,
        staff_en_route: 0,
        gap: 2,
        inputs: ["arrivals", "entry_share", "entries", "queue", "operations"],
      },
    ],
  });
  const operatiuni = (): Corp200<"/v1/events/{event_id}/operations", "get"> => ({
    event_id: EV,
    run_id: "seara-fum",
    as_of: iso(acumSeara()),
    received_at: iso(Date.now()),
    age_seconds: 2,
    status: "ok",
    simulated: true,
    gates: [],
    posts: [],
    incidents: [],
    staff_pool: [],
  });

  function anunta<K extends keyof MesajLive>(nume: K, corp: MesajLive[K]) {
    for (const c of clienti) c.write(`event: ${nume}\ndata: ${JSON.stringify(corp)}\n\n`);
  }
  const ping = setInterval(() => {
    for (const c of clienti) c.write(": ping\n\n");
  }, 2000);

  /** Starea deciziei, din acțiunile ei, în ordinea din contract (`DecisionStatus`). */
  const ORDINE: S["DecisionStatus"][] = ["proposed", "executing", "undoing", "applied", "undone", "refused", "failed", "rejected", "expired"];
  function schimba(d: S["Decision"]) {
    d.revision = ++revizie;
    d.status = ORDINE.find((s) => d.actions.some((a) => a.status === s)) ?? "noted";
    d.updated_at = iso(Date.now());
    anunta("decision", structuredClone(d));
  }

  /** O propunere nouă, care așteaptă acceptul, anunțată pe fluxul live. */
  function adaugaPropunere(): S["Decision"] {
    numar++;
    const acum = acumSeara();
    const d: S["Decision"] = {
      id: randomUUID(),
      event_id: EV,
      run_id: "seara-fum",
      revision: 0,
      kind: "action",
      status: "proposed",
      mode: mod,
      trigger: { kind: "problem", problem_id: "gate-understaffed:poarta-vest", problem_kind: "gate_understaffed", place: VEST },
      summary: `Propunerea de probă ${numar}: mut 2 angajați de la Poarta Arenei la Acces rapid Vest.`,
      reasoning: "În 15 minute ajung aproximativ 1.600 de oameni la Acces rapid Vest, iar poarta are un angajat din trei.",
      evidence: [
        { metric: "gate.gap", label: "Angajați lipsă", unit: "staff", place: VEST, value: 2, source: "gate_staffing", as_of: iso(acum) },
      ],
      actions: [
        {
          id: randomUUID(),
          action: { kind: "move_staff", role: "gate", count: 2, from: { kind: "gate", id: "poarta-arena" }, to: { kind: "gate", id: "poarta-vest" } },
          summary: "2 angajați de poartă, de la Poarta Arenei la Acces rapid Vest",
          autonomy: "needs_acceptance",
          status: "proposed",
          expires_at: iso(acum + 10 * 60_000),
          undoable: false,
        },
      ],
      model: "claude-opus-5-5",
      decided_at: iso(acum),
      created_at: iso(Date.now()),
      updated_at: iso(Date.now()),
      simulated: true,
    };
    decizii.push(d);
    schimba(d);
    return d;
  }

  const raspunde = (res: http.ServerResponse, status: number, corp?: unknown) => {
    res.writeHead(status, corp === undefined ? {} : { "Content-Type": "application/json" });
    res.end(corp === undefined ? undefined : JSON.stringify(corp));
  };
  const eroare = (res: http.ServerResponse, status: number, code: string) => raspunde(res, status, { code, message: code } satisfies S["Error"]);
  const are = (d: S["Decision"], s: S["ActionStatus"]) => d.actions.some((a) => a.status === s);
  const dupa = (f: () => void) => setTimeout(f, intarziereMs);

  async function trateaza(req: http.IncomingMessage, res: http.ServerResponse) {
    const url = new URL(req.url ?? "/", "http://x");
    const p = url.pathname;
    let corp = "";
    for await (const bucata of req) corp += bucata;
    const cheie = `${req.method} ${p.replace(EV, "{event_id}").replace(/[0-9a-f-]{36}/, "{id}")}`;
    const cuToken = req.headers.authorization === `Bearer ${token}`;
    apeluri.push({ metoda: req.method ?? "", cale: `${p}${url.search}`, cheie, cuToken, corp });
    if (!cuToken) return eroare(res, 401, "unauthorized");

    if (req.method === "GET" && p === "/v1/clock") return raspunde(res, 200, ceas());
    if (req.method === "GET" && p === `${E}/live`) {
      res.writeHead(200, { "Content-Type": "text/event-stream", "Cache-Control": "no-store" });
      clienti.add(res);
      req.on("close", () => clienti.delete(res));
      // La conectare: ceasul și starea agentului, fără decizii (contractul, `streamLive`).
      res.write(`event: clock\ndata: ${JSON.stringify(ceas())}\n\n`);
      res.write(`event: agent\ndata: ${JSON.stringify(stareAgent())}\n\n`);
      return;
    }
    if (req.method === "GET" && p === `${E}/gate-staffing`) return raspunde(res, 200, necesar());
    if (req.method === "GET" && p === `${E}/approach-rings`) return raspunde(res, 200, inele());
    if (req.method === "GET" && p === `${E}/operations`) return raspunde(res, 200, operatiuni());
    if (req.method === "GET" && p === `${E}/agent/policies`) return raspunde(res, 200, listaReguli());
    if (p === `${E}/agent/mode`) {
      if (req.method === "GET") return raspunde(res, 200, stareAgent());
      if (req.method === "PUT") {
        let cerut: Partial<S["AgentModeUpdate"]> = {};
        try {
          cerut = JSON.parse(corp);
        } catch {}
        if (cerut.mode !== "off" && cerut.mode !== "supervised" && cerut.mode !== "autonomous") return eroare(res, 422, "invalid");
        mod = cerut.mode;
        anunta("agent", stareAgent());
        return raspunde(res, 200, stareAgent() satisfies Corp200<"/v1/events/{event_id}/agent/mode", "put">);
      }
    }
    if (req.method === "GET" && p === `${E}/agent/decisions`) {
      const r = url.searchParams.get("after_revision");
      return raspunde(res, 200, lista(r === null ? null : Number(r), Number(url.searchParams.get("limit") ?? 50)));
    }
    const m = /^\/v1\/events\/[^/]+\/agent\/decisions\/([^/]+)(?:\/(accept|reject|undo))?$/.exec(p);
    const d = m ? decizii.find((x) => x.id === m[1]) : undefined;
    if (m && !d) return eroare(res, 404, "not_found");
    if (m && d && req.method === "GET" && !m[2]) return raspunde(res, 200, d satisfies Corp200<"/v1/events/{event_id}/agent/decisions/{decision_id}", "get">);
    if (m && d && req.method === "POST") {
      const acum = iso(acumSeara());
      if (m[2] === "accept") {
        if (are(d, "executing") || are(d, "applied")) return raspunde(res, 200, d);
        if (!are(d, "proposed")) return eroare(res, 409, "conflict");
        for (const a of d.actions.filter((x) => x.status === "proposed")) {
          a.status = "executing";
          a.accepted_at = acum;
          a.command_id = randomUUID();
          delete a.expires_at;
        }
        schimba(d);
        dupa(() => {
          for (const a of d.actions.filter((x) => x.status === "executing")) {
            a.status = "applied";
            a.applied_at = iso(acumSeara());
            a.undoable = true;
            a.undo_until = iso(acumSeara() + 30 * 60_000);
          }
          schimba(d);
        });
        return raspunde(res, 200, structuredClone(d) satisfies Corp200<"/v1/events/{event_id}/agent/decisions/{decision_id}/accept", "post">);
      }
      if (m[2] === "undo") {
        if (are(d, "undoing") || are(d, "undone")) return raspunde(res, 200, d);
        if (!d.actions.some((a) => a.status === "applied" && a.undoable)) return eroare(res, 409, "conflict");
        for (const a of d.actions.filter((x) => x.status === "applied" && x.undoable)) {
          a.status = "undoing";
          a.undoable = false;
          a.undo_command_id = randomUUID();
        }
        schimba(d);
        dupa(() => {
          for (const a of d.actions.filter((x) => x.status === "undoing")) {
            a.status = "undone";
            a.undone_at = iso(acumSeara());
          }
          schimba(d);
        });
        return raspunde(res, 200, structuredClone(d) satisfies Corp200<"/v1/events/{event_id}/agent/decisions/{decision_id}/undo", "post">);
      }
      if (m[2] === "reject") {
        if (!are(d, "proposed")) return eroare(res, 409, "conflict");
        for (const a of d.actions.filter((x) => x.status === "proposed")) a.status = "rejected";
        schimba(d);
        return raspunde(res, 200, structuredClone(d) satisfies Corp200<"/v1/events/{event_id}/agent/decisions/{decision_id}/reject", "post">);
      }
    }
    // Ce nu ține de agent (ocuparea, sosirile): serverul nu are încă endpoint-ul.
    return eroare(res, 404, "not_found");
  }

  const server = http.createServer((req, res) => {
    trateaza(req, res).catch(() => {
      if (!res.headersSent) eroare(res, 500, "server_error");
      else res.end();
    });
  });

  return {
    adaugaPropunere,
    mod: () => mod,
    /** Câte apeluri a primit o cheie („POST /v1/events/{event_id}/agent/decisions/{id}/accept”). */
    numara: (cheie: string) => apeluri.filter((a) => a.cheie === cheie).length,
    apeluri: (cheie?: string) => apeluri.filter((a) => cheie === undefined || a.cheie === cheie),
    asculta(port: number, gazda = "127.0.0.1"): Promise<number> {
      return new Promise((gata, esec) => {
        server.once("error", esec);
        server.listen(port, gazda, () => gata((server.address() as AddressInfo).port));
      });
    },
    inchide(): Promise<void> {
      clearInterval(ping);
      for (const c of clienti) c.destroy();
      clienti.clear();
      server.closeAllConnections();
      return new Promise((gata) => server.close(() => gata()));
    },
  };
}

export type ServerDeProba = ReturnType<typeof creeazaServerDeProba>;
