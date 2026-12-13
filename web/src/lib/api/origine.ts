/**
 * Spune dacă o cerere de scriere vine din altă parte decât din paginile panoului. Fără regula asta, orice pagină
 * deschisă în același browser ar putea trimite comenzi în numele operatorului.
 *
 * Semnalul principal este `Sec-Fetch-Site`: îl pune browserul, iar o pagină nu îl poate falsifica. Pentru `Origin`
 * se compară gazdele, nu originile întregi: panoul rulează în spatele tunelului care termină TLS, deci serverul își
 * vede propria adresă ca `http://0.0.0.0:3000`, nu ca adresa publică pe care o trimite browserul în `Origin`. Gazda
 * la care s-a adresat browserul vine din `X-Forwarded-Host` (prima valoare) sau, în lipsa lui, din `Host`.
 *
 * O cerere fără `Origin` trece: așa arată clienții care nu sunt browsere. Comenzile simulatorului și scrierile
 * agentului (acceptă, respinge, anulează, modul, ștergerea unei reguli) cer în plus PIN-ul operatorului (`pinBun`,
 * `CONTROL_PIN`); fără PIN configurat, ca la dezvoltarea locală, trec.
 */
export function dinAltaParte(cerere: Request): boolean {
  const loc = cerere.headers.get("sec-fetch-site");
  if (loc !== null && loc !== "same-origin") return true;
  const origine = cerere.headers.get("origin");
  if (origine === null) return false;
  const gazda = (cerere.headers.get("x-forwarded-host")?.split(",")[0].trim() || cerere.headers.get("host")?.trim() || "").toLowerCase();
  try {
    return gazda === "" || new URL(origine).host.toLowerCase() !== gazda;
  } catch {
    // `Origin: null` (pagini izolate, fișiere locale) sau o valoare care nu e adresă.
    return true;
  }
}
