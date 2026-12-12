import "server-only";

/**
 * Legătura cu camera de control a simulatorului (simulator/PROTOCOL.md). Browserul nu ajunge la simulator: o singură
 * conexiune, ținută de serverul Next.js, servește toate panourile deschise.
 */
const ADRESA = process.env.SIM_URL ?? "ws://127.0.0.1:8765/ws";
/** Cine are PIN-ul conduce simularea. Fără el în configurare, controlul e liber, ca pe un laptop. */
const PIN = process.env.CONTROL_PIN ?? "";

type Json = Record<string, unknown>;
type Ascultator = (nume: string, date: unknown) => void;
type Asteptat = { gata: (raspuns: Json) => void; expira: ReturnType<typeof setTimeout> };

/** Bitul din cadrul de poziții care spune că omul este din personal. */
const PERSONAL = 4;
const JURNAL = 60;

class Legatura {
  private ws: WebSocket | null = null;
  private ascultatori = new Set<Ascultator>();
  private asteptate = new Map<number, Asteptat>();
  private urmatorul = 1;
  private inchidere: ReturnType<typeof setTimeout> | undefined;
  private reincearca: ReturnType<typeof setTimeout> | undefined;
  /** Ce primește un panou care tocmai s-a deschis. */
  private ultimele = new Map<string, unknown>();
  private jurnal: unknown[] = [];

  aboneaza(f: Ascultator) {
    clearTimeout(this.inchidere);
    this.ascultatori.add(f);
    this.porneste();
    f("legatura", { activa: this.ws?.readyState === WebSocket.OPEN });
    for (const [nume, date] of this.ultimele) f(nume, date);
    f("log", this.jurnal);
    return () => {
      this.ascultatori.delete(f);
      // Fără niciun panou deschis, simulatorul nu mai trimite degeaba.
      this.inchideFaraPanouri();
    };
  }

  private inchideFaraPanouri() {
    clearTimeout(this.inchidere);
    if (this.ascultatori.size === 0) this.inchidere = setTimeout(() => this.ascultatori.size === 0 && this.ws?.close(), 5000);
  }

  async comanda(comanda: Json): Promise<Json> {
    if (this.ws?.readyState !== WebSocket.OPEN) {
      this.porneste();
      await new Promise((gata) => setTimeout(gata, 700));
    }
    const ws = this.ws;
    if (ws?.readyState !== WebSocket.OPEN) return { type: "error", message: "Simulatorul nu răspunde." };
    const req = this.urmatorul++;
    return new Promise((gata) => {
      const expira = setTimeout(() => {
        this.asteptate.delete(req);
        gata({ type: "error", message: "Simulatorul nu a răspuns la timp." });
      }, 8000);
      this.asteptate.set(req, { gata, expira });
      ws.send(JSON.stringify({ ...comanda, req }));
    }).finally(() => this.inchideFaraPanouri()) as Promise<Json>;
  }

  private trimite(nume: string, date: unknown) {
    for (const f of this.ascultatori) f(nume, date);
  }

  private porneste() {
    if (this.ws && this.ws.readyState <= WebSocket.OPEN) return;
    clearTimeout(this.reincearca);
    const ws = new WebSocket(ADRESA);
    ws.binaryType = "arraybuffer";
    this.ws = ws;
    ws.onopen = () => {
      ws.send(JSON.stringify({ cmd: "subscribe", fps: 2 }));
      this.trimite("legatura", { activa: true });
    };
    ws.onmessage = ({ data }) => (typeof data === "string" ? this.mesaj(JSON.parse(data)) : this.cadru(data as ArrayBuffer));
    ws.onerror = () => {};
    ws.onclose = () => {
      if (this.ws !== ws) return;
      this.ws = null;
      this.ultimele.clear();
      this.jurnal = [];
      for (const { gata, expira } of this.asteptate.values()) {
        clearTimeout(expira);
        gata({ type: "error", message: "Legătura cu simulatorul s-a întrerupt." });
      }
      this.asteptate.clear();
      this.trimite("legatura", { activa: false });
      if (this.ascultatori.size > 0) this.reincearca = setTimeout(() => this.porneste(), 2000);
    };
  }

  private mesaj(m: Json) {
    if (typeof m.req === "number" && this.asteptate.has(m.req)) {
      const { gata, expira } = this.asteptate.get(m.req)!;
      clearTimeout(expira);
      this.asteptate.delete(m.req);
      gata(m);
      if (m.type === "ok" || m.type === "error") return;
    }
    if (m.type === "hello") {
      const harta = m.map as Json;
      // Harta o are deja panoul; din a simulatorului trebuie doar porțile, pentru trecerea de la metri la coordonate.
      m = { ...m, map: { gates: harta.gates } };
      this.jurnal = [];
      // Setările rulării dinainte nu trebuie să le acopere pe cele noi la un panou deschis mai târziu.
      this.ultimele.delete("settings");
    } else if (m.type === "log") {
      const noi = m.entries as unknown[];
      this.jurnal = [...this.jurnal, ...noi].slice(-JURNAL);
      return this.trimite("log", noi);
    }
    if (m.type === "hello" || m.type === "status" || m.type === "settings") {
      this.ultimele.set(m.type, m);
      this.trimite(m.type, m);
    }
  }

  /** Din cadrul binar rămân doar oamenii din personal: vizitatorii vin de la API, ca telefoane. */
  private cadru(date: ArrayBuffer) {
    const v = new DataView(date);
    if (v.getUint8(0) !== 1) return;
    const n = v.getUint32(4, true);
    const personal: [number, number, number][] = [];
    for (let i = 0; i < n; i++) {
      if (!(v.getUint8(16 + 8 * n + 4 * i) & PERSONAL)) continue;
      const loc = 16 + 4 * n + 4 * i;
      personal.push([v.getUint32(16 + 4 * i, true), v.getInt16(loc, true) / 10, v.getInt16(loc + 2, true) / 10]);
    }
    this.ultimele.set("personal", personal);
    this.trimite("personal", personal);
  }
}

// În dezvoltare, Next.js reîncarcă modulele; legătura rămâne una singură.
const global = globalThis as typeof globalThis & { simulator?: Legatura };
export const simulator = (global.simulator ??= new Legatura());

export const arePin = PIN !== "";
export const pinBun = (cerere: Request) => !arePin || cerere.headers.get("x-control-pin") === PIN;

/** Doar comenzile pe care le știe panoul; `inspect` și `watch` ar arăta oameni unul câte unul. */
export const COMENZI = new Set([
  "clock", "step", "set", "restart", "mode", "wave", "gate", "zone", "path", "incident", "direct", "staff",
  "challenge", "challenge_clear",
]);
