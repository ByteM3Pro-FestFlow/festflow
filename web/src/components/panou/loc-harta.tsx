import { MapPinned } from "lucide-react";
import { Card } from "@/components/ui/card";

// Locul hărții live. MapLibre intră aici când există harta demo (GeoJSON) și fluxul de poziții.
export function LocHarta() {
  return (
    <Card className="min-h-64 items-center justify-center gap-2 border border-dashed border-input bg-transparent px-6 text-center ring-0 lg:min-h-80">
      <MapPinned aria-hidden className="size-8 text-muted-foreground" />
      <h2 className="text-base font-medium">Harta live</h2>
      <p className="max-w-sm text-sm text-muted-foreground">Se leagă aici când este gata harta demo cu zonele.</p>
    </Card>
  );
}
