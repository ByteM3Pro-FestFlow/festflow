// Apelurile spre API pleacă de pe serverul Next.js, ca tokenul să nu ajungă niciodată în browser.
const ADRESA = process.env.API_URL ?? "https://api.andreinita.com";
export const EVENIMENT = "beach-please-2025";

export const cereApi = (cale: string, signal: AbortSignal) =>
  fetch(`${ADRESA}${cale}`, {
    signal,
    cache: "no-store",
    headers: process.env.API_TOKEN ? { Authorization: `Bearer ${process.env.API_TOKEN}` } : {},
  });
