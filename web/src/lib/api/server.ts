// Apelurile spre API pleacă de pe serverul Next.js, ca tokenul să nu ajungă niciodată în browser.
const ADRESA = process.env.API_URL ?? "https://api.andreinita.com";
export const EVENIMENT = "beach-please-2025";

/** Fără `corp` citește; cu el, trimite (implicit cu POST). `metoda` alege alt verb: PUT pentru mod, DELETE pentru ștergeri. */
export const cereApi = (cale: string, signal: AbortSignal, corp?: string, metoda?: "POST" | "PUT" | "DELETE") =>
  fetch(`${ADRESA}${cale}`, {
    signal,
    cache: "no-store",
    method: metoda ?? (corp === undefined ? "GET" : "POST"),
    body: corp,
    headers: {
      ...(process.env.API_TOKEN && { Authorization: `Bearer ${process.env.API_TOKEN}` }),
      ...(corp !== undefined && { "Content-Type": "application/json" }),
    },
  });
