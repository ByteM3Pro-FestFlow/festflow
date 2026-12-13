// Ce scrie serverul panoului în jurnal despre PIN-ul scrierilor spre agent. Liniile nu poartă nicio valoare: nici PIN-ul
// trimis, nici adresa celui care l-a trimis. Nu blochează nimic: un panou fără PIN rămâne deschis, doar spune asta.

export const AVERTISMENT_FARA_PIN = "Panoul rulează fără CONTROL_PIN: comenzile către agent nu cer PIN.";
export const AVERTISMENT_PIN_GRESIT = "PIN greșit la o comandă către agent.";
/** Cel mult o linie despre un PIN greșit în acest interval. */
export const PAUZA_PIN_GRESIT_MS = 60_000;

export function creeazaAvertismente(avertizeaza: (text: string) => void, acum: () => number) {
  let faraPinSpus = false;
  let pinGresitLa: number | null = null;
  return {
    /** După paza unei scrieri (`verificaScriere`): `refuz` este ce a hotărât ea, `arePin` dacă e configurat un PIN. */
    dupaPaza(refuz: { status: number; cod: string } | null, arePin: boolean) {
      if (refuz?.cod === "pin") {
        const t = acum();
        if (pinGresitLa === null || t - pinGresitLa >= PAUZA_PIN_GRESIT_MS) {
          pinGresitLa = t;
          avertizeaza(AVERTISMENT_PIN_GRESIT);
        }
        return;
      }
      // O cerere oprită de origine sau de secțiunea oprită nu e o comandă; una prea mare a trecut de PIN.
      if (arePin || faraPinSpus || (refuz !== null && refuz.cod !== "prea_mare")) return;
      faraPinSpus = true;
      avertizeaza(AVERTISMENT_FARA_PIN);
    },
  };
}
