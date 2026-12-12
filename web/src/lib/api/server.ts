import "server-only";

// Tokenul API-ului rămâne aici, pe server. Browserul ajunge doar la rutele din src/app/api,
// deci nu poate nici să golească seara, nici să schimbe ceasul.
const ADRESA = (process.env.API_URL ?? "http://127.0.0.1:8000").replace(/\/$/, "");
const TOKEN = process.env.API_TOKEN ?? "";

export const EVENIMENT = "beach-please-2025";

export const apel = (cale: string, init: RequestInit = {}) =>
  fetch(`${ADRESA}${cale}`, {
    ...init,
    cache: "no-store",
    headers: { Authorization: `Bearer ${TOKEN}`, "Content-Type": "application/json", ...init.headers },
  });

export const indisponibil = () =>
  Response.json({ code: "api_unavailable", message: "API-ul nu răspunde." }, { status: 502 });
