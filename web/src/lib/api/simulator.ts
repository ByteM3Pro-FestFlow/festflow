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
/** Bitul care spune că omul are bilet. */
const BILET = 1;
const JURNAL = 60;
/** Cât rămâne deschisă legătura după o citire a paginii de business, care întreabă la 5 secunde. */
const PAUZA_CITIRE = 20_000;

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
  /** `hello.map.queue_sensors`, ținuți doar aici: fluxul spre browser rămâne mic, iar pagina de business îi citește cu `standuri()`. */
  private senzoriCoada: unknown[] | null = null;
  /** Când a citit ultima oară pagina de business; cât timp citește, legătura nu se închide între două citiri. */
  private citit = 0;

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
    if (this.ascultatori.size > 0) return;
    const peste = Math.max(5000, this.citit + PAUZA_CITIRE - Date.now());
    this.inchidere = setTimeout(() => this.ascultatori.size === 0 && this.ws?.close(), peste);
  }

  /**
   * Senzorii de coadă și ultima stare, din memoria legăturii: doar citire, nicio comandă. Fără legătură, o deschide și
   * așteaptă puțin primul `hello` și primul `status`; `null` dacă simulatorul nu răspunde.
   */
  async standuri(): Promise<{ senzori: unknown[]; stare: Json } | null> {
    this.citit = Date.now();
    const acum = () => {
      const stare = this.ultimele.get("status") as Json | undefined;
      return this.senzoriCoada && stare ? { senzori: this.senzoriCoada, stare } : null;
    };
    if (!acum()) {
      this.porneste();
      for (let i = 0; i < 12 && !acum() && this.ws; i++) await new Promise((gata) => setTimeout(gata, 150));
    }
    this.inchideFaraPanouri();
    return acum();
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
      this.senzoriCoada = null;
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
      this.senzoriCoada = Array.isArray(harta.queue_sensors) ? harta.queue_sensors : [];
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

  /**
   * Cadrul binar, împărțit în două: personalul, cu id, pentru camera de control, și toți vizitatorii, pentru hartă.
   * Vizitatorii pleacă strâns, în base64: id-uri `u32`, apoi `x, y` în decimetri `i16`, apoi câte un octet „are bilet”.
   */
  private cadru(date: ArrayBuffer) {
    const v = new DataView(date);
    if (v.getUint8(0) !== 1) return;
    const n = v.getUint32(4, true);
    const personal: [number, number, number][] = [];
    let m = 0;
    for (let i = 0; i < n; i++) if (!(v.getUint8(16 + 8 * n + 4 * i) & PERSONAL)) m++;
    const strans = new DataView(new ArrayBuffer(9 * m));
    let k = 0;
    for (let i = 0; i < n; i++) {
      const steaguri = v.getUint8(16 + 8 * n + 4 * i);
      const loc = 16 + 4 * n + 4 * i;
      const [id, x, y] = [v.getUint32(16 + 4 * i, true), v.getInt16(loc, true), v.getInt16(loc + 2, true)];
      if (steaguri & PERSONAL) {
        personal.push([id, x / 10, y / 10]);
        continue;
      }
      strans.setUint32(4 * k, id, true);
      strans.setInt16(4 * m + 4 * k, x, true);
      strans.setInt16(4 * m + 4 * k + 2, y, true);
      strans.setUint8(8 * m + k, steaguri & BILET);
      k++;
    }
    const oameni = { n: m, date: Buffer.from(strans.buffer).toString("base64") };
    this.ultimele.set("personal", personal);
    this.ultimele.set("oameni", oameni);
    this.trimite("personal", personal);
    this.trimite("oameni", oameni);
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
