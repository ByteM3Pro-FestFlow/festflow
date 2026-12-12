// Turul demo: pașii pe care butonul „Demo” îi rulează singur pe simularea reală, cât vorbesc prezentatorii.
// Comenzile sunt cele din simulator/PROTOCOL.md, trimise ca din fila Control. Ordinea și textele se schimbă doar aici.
import type { Comanda, StareSim } from "./simulator";

export type Pas = {
  /** Ce citește sala, pe bara de jos. */
  titlu: string;
  /** Ce se trimite la intrarea în pas; o funcție când comanda depinde de starea de atunci (de exemplu id-ul unui incident). */
  comenzi: Comanda[] | ((s: StareSim | null) => Comanda[]);
  /** Viteza serii cât ține pasul. Turul o pune la loc dacă scenariul sau altcineva o schimbă. */
  viteza: number;
  /** Pasul ține atâtea secunde reale… */
  tine?: number;
  /** …sau până la această oră a serii (secunde simulate de la 17:00, vezi `ora`)… */
  panaLa?: number;
  /** …sau până când starea simulatorului arată asta. */
  panaCand?: (s: StareSim) => boolean;
  /** Pentru așteptările după stare: cel mult atâtea secunde reale. */
  celMult?: number;
};

/** Ora serii, ca secunde simulate de la 17:00; orele de după miezul nopții țin de aceeași seară. */
export function ora(text: string) {
  const [h, m] = text.split(":").map(Number);
  return (((h + 24 - 17) % 24) * 60 + m) * 60;
}

/** Viteza la care rămâne seara după tur sau după „Oprește”. */
export const VITEZA_CALMA = 10;
export const SCENARIU = "seara-demo";

const pornit = (viteza: number): Comanda => ({ cmd: "clock", running: true, speed: viteza });

export const PASI: Pas[] = [
  {
    titlu: "O seară nouă de festival: pornim de la 17:00 și derulăm până vin primii oameni",
    comenzi: [{ cmd: "restart", scenario: SCENARIU }, { cmd: "set", key: "dispatcher", value: true }, pornit(600)],
    viteza: 600,
    panaLa: ora("18:30"),
    celMult: 40,
  },
  {
    titlu: "18:30. Încetinim: lumea intră pe la cele două accese și se împarte pe zone",
    comenzi: [pornit(30)],
    viteza: 30,
    tine: 9,
  },
  {
    titlu: "Un val de 1.200 de oameni la Acces rapid Vest: coada crește, iar dispecerul trimite personal la poartă",
    comenzi: [{ cmd: "wave", count: 1200, gate: "poarta-vest", spread_s: 180, label: "Val demo la Vest" }],
    viteza: 30,
    tine: 8,
  },
  {
    // Închiderea vine cât coada e mare; drumul până la Est durează câteva minute ale serii.
    titlu: "Închidem Acces rapid Vest: coada se golește, oamenii pornesc spre Acces rapid Est",
    comenzi: [{ cmd: "gate", id: "poarta-vest", open: false }],
    viteza: 30,
    tine: 12,
  },
  {
    titlu: "Redeschidem Vestul: sosirile se împart din nou pe cele două accese",
    comenzi: [{ cmd: "gate", id: "poarta-vest", open: true }],
    viteza: 30,
    tine: 7,
  },
  {
    titlu: "Urgență medicală în Nibiru Arena: dispecerul trimite singur medicii",
    comenzi: [{ cmd: "challenge", kind: "medical", zone: "arena", severity: 2 }],
    viteza: 30,
    panaCand: (s) => (s.challenges ?? []).some((c) => c.label.startsWith("Urgență medicală") && (c.state === "resolved" || c.state === "failed")),
    celMult: 28,
  },
  {
    titlu: "Cade rețeaua: telefoanele tac, cifrele rămân pe loc",
    comenzi: [{ cmd: "incident", kind: "network_outage", duration_s: 3600 }],
    viteza: 30,
    tine: 10,
  },
  {
    titlu: "Rețeaua revine: telefoanele trimit ce au strâns și cifrele ajung din urmă",
    comenzi: (s) => (s?.incidents ?? []).filter((i) => i.kind === "network_outage").map((i) => ({ cmd: "incident", kind: "clear", id: i.id })),
    viteza: 30,
    tine: 8,
  },
  {
    titlu: "Derulăm spre headliner: Arena se umple, iar prognoza pe artist urcă",
    comenzi: [pornit(600)],
    viteza: 600,
    panaLa: ora("23:45"),
    celMult: 75,
  },
  {
    titlu: "23:45, înainte de A$AP Rocky. Seara merge mai departe, în ritm calm",
    comenzi: [pornit(VITEZA_CALMA)],
    viteza: VITEZA_CALMA,
    tine: 6,
  },
];
