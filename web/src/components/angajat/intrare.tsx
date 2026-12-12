"use client";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { seteazaAngajat } from "@/lib/angajat";
import { ZONE } from "@/lib/harta";
import { MOBILI } from "@/lib/personal";

// `randomUUID` există doar pe HTTPS sau pe localhost; deschisă prin adresa din rețea a laptopului,
// pagina are doar `getRandomValues`.
const idNou = () =>
  crypto.randomUUID?.() ?? Array.from(crypto.getRandomValues(new Uint8Array(16)), (b) => b.toString(16).padStart(2, "0")).join("");

const camp =
  "h-11 w-full rounded-md border border-foreground/8 bg-foreground/3 px-3 text-[16px] outline-none transition-[border-color,box-shadow] focus-visible:border-primary focus-visible:ring-3 focus-visible:ring-ring/25 lg:h-9 lg:text-sm";

/** Fără cont și fără parolă, ca în restul demo-ului: prenumele și zona ajung ca angajatul să primească cererile lui. */
export function Intrare() {
  return (
    <Card>
      <CardHeader>
        <CardTitle>Intră în tură</CardTitle>
        <CardDescription>Spune cine ești, ca să primești cererile pentru zona ta.</CardDescription>
      </CardHeader>
      <CardContent>
        <form
          className="flex flex-col gap-3"
          onSubmit={(e) => {
            e.preventDefault();
            const f = new FormData(e.currentTarget);
            const nume = String(f.get("nume")).trim();
            if (nume) seteazaAngajat({ id: idNou(), nume, zona: String(f.get("zona")) });
          }}
        >
          <label className="flex flex-col gap-1 text-sm" htmlFor="angajat-nume">
            Prenume
            <input id="angajat-nume" name="nume" required maxLength={40} autoComplete="off" className={camp} />
          </label>
          <label className="flex flex-col gap-1 text-sm" htmlFor="angajat-zona">
            Unde lucrezi
            <select id="angajat-zona" name="zona" defaultValue="scena-centrala" className={camp}>
              {ZONE.map((z) => (
                <option key={z.id} value={z.id}>{z.nume}</option>
              ))}
              <option value={MOBILI}>Fără zonă fixă</option>
            </select>
          </label>
          <Button type="submit" className="mt-1 h-11 text-base lg:h-9 lg:text-sm">Începe tura</Button>
        </form>
      </CardContent>
    </Card>
  );
}
