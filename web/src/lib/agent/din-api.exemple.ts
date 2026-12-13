// DATE DE TEST. Exemplele din contract (`contracts/openapi.yaml`, blocurile `example:`), copiate ca obiecte, pentru
// testele din `din-api.test.ts`. Nu se importă din cod care ajunge în browser. Fiecare spune de unde vine; testul
// „exemplele copiate sunt încă în contract” pică dacă exemplul din contract se schimbă.
import type { components } from "../api/schema";

type S = components["schemas"];

/** `GET /v1/events/{event_id}/agent/mode`, exemplul răspunsului 200 (`getAgentState`). */
export const STARE_AGENT: S["AgentState"] = {
  event_id: "beach-please-2025",
  mode: "autonomous",
  status: "running",
  available: true,
  model: "claude-opus-5-5",
  last_decision_at: "2025-07-12T18:30:30Z",
  updated_at: "2026-12-13T09:14:05Z",
};

/** `GET /v1/events/{event_id}/agent/decisions`, exemplul răspunsului 200 (`listDecisions`). */
export const LISTA_DECIZII: S["DecisionList"] = {
  event_id: "beach-please-2025",
  as_of: "2025-07-12T18:41:00Z",
  simulated: true,
  revision: 42,
  decisions: [
    {
      id: "6b1f0c52-7d3e-4a2b-9c41-0e5f8a7d2b90",
      event_id: "beach-please-2025",
      run_id: "seara-agent-7f3a",
      revision: 42,
      kind: "action",
      status: "applied",
      mode: "autonomous",
      trigger: {
        kind: "problem",
        problem_id: "gate-understaffed:poarta-vest",
        problem_kind: "gate_understaffed",
        place: { kind: "gate", id: "poarta-vest", name: "Acces rapid Vest" },
      },
      summary: "Mut 2 angajați de la Poarta Arenei la Acces rapid Vest.",
      reasoning:
        "În 15 minute ajung aproximativ 1.600 de oameni la Acces rapid Vest, iar poarta are un angajat din trei și nimeni pe drum. Poarta Arenei are doi în plus și nicio coadă.",
      evidence: [
        {
          metric: "gate.arriving_15m",
          label: "Sosiri în 15 minute",
          unit: "people",
          place: { kind: "gate", id: "poarta-vest", name: "Acces rapid Vest" },
          estimate: { hidden: false, people: 1612, devices: 322 },
          source: "gate_staffing",
          as_of: "2025-07-12T18:30:00Z",
        },
        {
          metric: "gate.gap",
          label: "Angajați lipsă",
          unit: "staff",
          place: { kind: "gate", id: "poarta-vest", name: "Acces rapid Vest" },
          value: 2,
          source: "gate_staffing",
          as_of: "2025-07-12T18:30:00Z",
        },
      ],
      actions: [
        {
          id: "0d9c3a11-5b7e-4f60-8a21-3c4d5e6f7a80",
          action: { kind: "move_staff", role: "gate", count: 2, from: { kind: "gate", id: "poarta-arena" }, to: { kind: "gate", id: "poarta-vest" } },
          summary: "2 angajați de poartă, de la Poarta Arenei la Acces rapid Vest",
          autonomy: "automatic",
          status: "applied",
          command_id: "4e2a7b90-1c3d-4e5f-a6b7-c8d9e0f1a2b3",
          applied_at: "2025-07-12T18:30:40Z",
          undoable: true,
          undo_until: "2025-07-12T20:46:40Z",
        },
      ],
      outcome: {
        measured_at: "2025-07-12T18:40:40Z",
        figures: [
          {
            metric: "gate.wait_seconds",
            label: "Așteptare la poartă",
            unit: "seconds",
            place: { kind: "gate", id: "poarta-vest", name: "Acces rapid Vest" },
            source: "operations",
            before: 144,
            after: 95,
            better: "lower",
          },
        ],
      },
      model: "claude-opus-5-5",
      decided_at: "2025-07-12T18:30:30Z",
      created_at: "2026-12-13T09:14:07Z",
      updated_at: "2026-12-13T09:14:16Z",
      simulated: true,
    },
  ],
};

/** `GET /v1/events/{event_id}/gate-staffing`, exemplul răspunsului 200 (`getGateStaffing`). */
export const NECESAR_PORTI: S["GateStaffing"] = {
  event_id: "beach-please-2025",
  as_of: "2025-07-12T18:30:00Z",
  simulated: true,
  horizon_seconds: 900,
  arrivals_source: "entry_share",
  operations_status: "ok",
  operations_as_of: "2025-07-12T18:30:00Z",
  target_wait_seconds: 120,
  lane_rate_per_minute: 25,
  min_staff: 1,
  max_staff: 12,
  gates: [
    {
      gate_id: "poarta-arena",
      name: "Poarta Arenei",
      zone_id: "arena",
      open: true,
      entries_5m: 55,
      queue: 0,
      wait_seconds: 0,
      lanes: 6,
      base_lanes: 3,
      lanes_needed: 1,
      staff_needed: 1,
      staff_present: 3,
      staff_en_route: 0,
      gap: -2,
      inputs: ["entries", "queue", "operations"],
    },
    {
      gate_id: "poarta-est",
      name: "Acces rapid Est",
      zone_id: "perimetru",
      open: true,
      arriving_15m: { hidden: false, people: 208, devices: 42 },
      arrival_share: 0.11,
      entries_5m: 40,
      queue: 12,
      wait_seconds: 7,
      lanes: 4,
      base_lanes: 2,
      lanes_needed: 1,
      staff_needed: 1,
      staff_present: 2,
      staff_en_route: 0,
      gap: -1,
      inputs: ["arrivals", "entry_share", "entries", "queue", "operations"],
    },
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
};

/**
 * `GET /v1/events/{event_id}/operations`, exemplul răspunsului 200 (`getOperations`). Copiate întocmai: antetul,
 * `score`; listele `gates`, `posts`, `incidents`, `staff_pool` și `stands` sunt goale aici, fiindcă transformarea nu le
 * citește (porțile vin din `/gate-staffing`).
 */
export const OPERATIUNI: S["Operations"] = {
  event_id: "beach-please-2025",
  run_id: "seara-agent-2c91",
  as_of: "2025-07-12T18:29:30Z",
  received_at: "2026-12-13T09:14:05Z",
  age_seconds: 2,
  status: "ok",
  simulated: true,
  gates: [],
  posts: [],
  incidents: [],
  staff_pool: [],
  score: {
    now: { coverage: 0.92, needs_open: 1, staff_shortfall: 2, incidents_open: 1 },
    live: {
      coverage_mean: 0.95,
      uncovered_staff_minutes: 12.5,
      max_gate_wait_seconds: 240,
      gate_queue_person_minutes: 310.5,
      incidents_resolved: 3,
      incidents_failed: 0,
      mean_response_seconds: 95,
      stand_served: 2140,
      stand_abandoned: 61,
      entered: 3900,
      moves: 14,
    },
    baselines: {
      no_dispatcher: {
        coverage_mean: 0.71,
        uncovered_staff_minutes: 96,
        max_gate_wait_seconds: 780,
        gate_queue_person_minutes: 2210,
        incidents_resolved: 1,
        incidents_failed: 2,
        stand_served: 2020,
        stand_abandoned: 140,
        entered: 3650,
        moves: 0,
      },
      dispatcher_only: {
        coverage_mean: 0.9,
        uncovered_staff_minutes: 31,
        max_gate_wait_seconds: 420,
        gate_queue_person_minutes: 905,
        incidents_resolved: 3,
        incidents_failed: 0,
        mean_response_seconds: 130,
        stand_served: 2100,
        stand_abandoned: 88,
        entered: 3820,
        moves: 22,
      },
    },
  },
};

/** `GET /v1/events/{event_id}/agent/policies`, exemplul răspunsului 200 (`listPolicies`). */
export const REGULI: S["PolicyList"] = {
  event_id: "beach-please-2025",
  policies: [{ id: "91c4e8d2-3a5b-4c6d-8e7f-0a1b2c3d4e5f", text: "Nu lăsa punctul medical sub doi oameni.", source: "human", created_at: "2026-12-13T09:02:11Z" }],
};

/** Valori din exemplele de mai sus, căutate în contract ca să se vadă că sunt încă acolo. */
export const AMPRENTE = [
  "6b1f0c52-7d3e-4a2b-9c41-0e5f8a7d2b90",
  "0d9c3a11-5b7e-4f60-8a21-3c4d5e6f7a80",
  "undo_until: '2025-07-12T20:46:40Z'",
  "people: 1612",
  "gap: -2",
  "gate_queue_person_minutes: 310.5",
  "mean_response_seconds: 130",
  "91c4e8d2-3a5b-4c6d-8e7f-0a1b2c3d4e5f",
  "last_decision_at: '2025-07-12T18:30:30Z'",
];
