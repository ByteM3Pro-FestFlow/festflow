import { regulaDinApi } from "@/lib/agent/din-api";
import { type RaspunsRegulaNoua, eroare, regulaDinCorp } from "@/lib/agent/rute";
import { CALE, cere, gresit, json, pazaScriere, reusit } from "../comun";

/** Cât poate avea corpul: o regulă are cel mult 280 de caractere. */
const LIMITA_CORP = 2048;

/**
 * Salvează o regulă propusă în chat, după clicul omului pe „Salvează ca regulă”. Corpul: `{ "text": "…" }`, 1..280 de
 * caractere fără spațiile de la capete. Întoarce regula salvată; 409 când sunt deja 20 de reguli.
 */
export async function POST(cerere: Request) {
  // Originea (403), secțiunea (404), PIN-ul (401), apoi `Content-Length` cel mult 2 KiB (413), înainte de a citi corpul.
  const paza = pazaScriere(cerere, { json: true, maxCorp: LIMITA_CORP });
  if (paza) return paza;
  const text = regulaDinCorp(await cerere.text());
  if (text === null) return gresit(400, "corp");
  const { iesire, date } = await cere(`${CALE}/agent/policies`, JSON.stringify({ text, source: "chat" }), "POST");
  if (reusit(iesire)) {
    const r = regulaDinApi(date);
    return r.ok ? json({ ok: true, regula: r.valoare } satisfies RaspunsRegulaNoua, 201) : json(eroare("regula_noua", { fel: "forma" }).corp, 502);
  }
  const { status, corp: e } = eroare("regula_noua", iesire);
  return json(e, status);
}
