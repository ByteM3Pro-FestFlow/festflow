import { CircleCheck, OctagonAlert, TriangleAlert } from "lucide-react";

/** Pragurile după care se colorează o zonă; în produs vin din panoul de admin. */
export function nivel(incarcare: number) {
  if (incarcare >= 1) return { nume: "Peste capacitate", Icon: OctagonAlert, culoare: "plin", bara: "bg-plin", text: "text-plin" };
  if (incarcare >= 0.8) return { nume: "Aproape plin", Icon: TriangleAlert, culoare: "aproape-plin", bara: "bg-aproape-plin", text: "text-aproape-plin" };
  return { nume: "Lejer", Icon: CircleCheck, culoare: "lejer", bara: "bg-lejer", text: "text-lejer" };
}
