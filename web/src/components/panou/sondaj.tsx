"use client";

import { Check, CircleCheck, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { seteazaAngajat, useAngajat } from "@/lib/angajat";
import { type Angajat, type Cerere, inMisiune, raspunde } from "@/lib/cereri";
import { ZONE, type ZonaId } from "@/lib/harta";
import { MOBILI } from "@/lib/personal";
import { ora } from "@/lib/program";
import { schimba } from "@/lib/stare-demo";

const numeZona = (id: ZonaId) => ZONE.find((z) => z.id === id)?.nume ?? id;
const camp =
  "h-11 w-full rounded-md border border-foreground/8 bg-foreground/3 px-4 text-[16px] sm:text-sm outline-none transition-[border-color,box-shadow] focus-visible:border-primary focus-visible:ring-3 focus-visible:ring-ring/25";

function CineEsti() {
  return (
    <Card>
      <CardHeader>
        <CardTitle>Cine ești?</CardTitle>
        <CardDescription>Ca să primești întrebările potrivite</CardDescription>
      </CardHeader>
      <CardContent>
        <form
          className="grid items-end gap-3 sm:grid-cols-[1fr_1fr_auto]"
          onSubmit={(e) => {
            e.preventDefault();
            const f = new FormData(e.currentTarget);
            const nume = String(f.get("nume")).trim();
            if (nume) seteazaAngajat({ id: crypto.randomUUID(), nume, zona: String(f.get("zona")) });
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
          <Button type="submit" size="lg" className="h-11 px-5">Continuă</Button>
        </form>
      </CardContent>
    </Card>
  );
}

function Intrebare({ cerere, eu }: { cerere: Cerere; eu: Angajat }) {
  const ales = cerere.raspunsuri.find((r) => r.id === eu.id)?.poate;
  const trimite = (poate: boolean) =>
    schimba(({ cereri }) => ({
      cereri: cereri.map((c) => (c.id === cerere.id ? raspunde(c, eu, poate, Date.now()) : c)),
    }));
  return (
    <li className="flex flex-col gap-3 rounded-lg border border-primary/28 bg-foreground/3 p-4">
      <div>
        <h3 className="font-heading text-2xl">
          {cerere.promovare ? `Poți promova ${cerere.numeZona}?` : `Poți merge la ${cerere.numeZona}?`}
        </h3>
        {cerere.promovare && (
          <p className="text-base">
            Stai la {cerere.promovare.numeLoc} și inviți oamenii la {cerere.numeZona}.
          </p>
        )}
        <p className="text-sm text-muted-foreground">Trimisă la {ora(cerere.trimisa)}. Pleci doar după ce confirmă adminul.</p>
      </div>
      <div role="group" aria-label={`Răspuns pentru ${cerere.numeZona}`} className="grid grid-cols-2 gap-3 sm:max-w-md">
        <Button variant={ales === true ? "default" : "outline"} aria-pressed={ales === true} className="h-14 text-base" onClick={() => trimite(true)}>
          <Check /> {cerere.promovare ? "Pot" : "Pot merge"}
        </Button>
        <Button variant={ales === false ? "default" : "outline"} aria-pressed={ales === false} className="h-14 text-base" onClick={() => trimite(false)}>
          <X /> Nu pot
        </Button>
      </div>
      {ales !== undefined && (
        <p role="status" className="text-sm">
          {ales ? "Ai răspuns că poți. Rămâi pe loc până la confirmare." : "Ai răspuns că nu poți."} Te poți răzgândi până
          atunci.
        </p>
      )}
    </li>
  );
}

export function Sondaj({ cereri }: { cereri: Cerere[] }) {
  const cont = useAngajat();
  if (!cont) return <CineEsti />;

  // După o mutare confirmată, angajatul ține de zona nouă. Cine nu are zonă fixă rămâne fără.
  const zona = cereri.reduce((z, c) => (!c.promovare && c.inchisa?.alesi.includes(cont.id) ? c.zona : z), cont.zona);
  const mobil = zona === MOBILI;
  const ocupat = cereri.some((c) => inMisiune(c) && c.inchisa?.alesi.includes(cont.id));
  const eu = { ...cont, zona };
  const deschise = cereri.filter((c) => !ocupat && !c.inchisa && c.grupuri.some((g) => g.de === zona));
  const ultima = cereri.findLast((c) => c.inchisa && c.raspunsuri.some((r) => r.id === eu.id && r.poate));

  return (
    <Card>
      <CardHeader>
        <CardTitle>Salut, {eu.nume}</CardTitle>
        <CardDescription className="flex flex-wrap items-center gap-x-2">
          {mobil ? "Nu ai zonă fixă." : `Ești la ${numeZona(zona)}.`}
          <button type="button" className="min-h-9 underline underline-offset-4 hover:text-foreground" onClick={() => seteazaAngajat(null)}>
            Nu ești tu?
          </button>
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-3">
        {ultima?.inchisa && (
          <p role="status" className="flex items-center gap-2 rounded-lg bg-primary/13 p-4 text-base">
            <CircleCheck aria-hidden className="size-5 shrink-0 text-primary" />
            {ultima.inchisa.alesi.includes(eu.id) ? (
              <span>
                <strong>
                  {!ultima.promovare
                    ? `Confirmat: mergi la ${ultima.numeZona}.`
                    : ultima.promovare.terminata
                      ? `Misiunea pentru ${ultima.numeZona} s-a încheiat. Mulțumim!`
                      : `Confirmat: mergi la ${ultima.promovare.numeLoc} și invită oamenii la ${ultima.numeZona}.`}
                </strong>
              </span>
            ) : (
              <span>
                Nu mai e nevoie pentru {ultima.numeZona}.{!mobil && ` Rămâi la ${numeZona(zona)}.`}
              </span>
            )}
          </p>
        )}
        {deschise.length > 0 ? (
          <ul className="flex flex-col gap-3">
            {deschise.map((c) => <Intrebare key={c.id} cerere={c} eu={eu} />)}
          </ul>
        ) : (
          <p className="text-sm text-muted-foreground">{ocupat ? "Când adminul încheie misiunea, o vezi aici." : "Nicio întrebare pentru tine acum. Când apare una, o vezi aici."}</p>
        )}
      </CardContent>
    </Card>
  );
}
