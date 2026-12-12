import { CircleCheck, OctagonAlert, TriangleAlert } from "lucide-react";

const APROAPE_PLIN = 0.8;

/** Cât de intens se colorează o zonă fără probleme: 0 când e goală, 1 când mai are puțin până la galben. */
export const intensitate = (incarcare: number) => Math.min(1, Math.max(0, incarcare / APROAPE_PLIN));

/** Pragurile după care se colorează o zonă; în produs vin din panoul de admin. */
export function nivel(incarcare: number) {
  if (incarcare >= 1) return { nume: "Peste capacitate", Icon: OctagonAlert, culoare: "plin", bara: "bg-plin", text: "text-plin" };
  if (incarcare >= APROAPE_PLIN) return { nume: "Aproape plin", Icon: TriangleAlert, culoare: "aproape-plin", bara: "bg-aproape-plin", text: "text-aproape-plin" };
  return { nume: "Lejer", Icon: CircleCheck, culoare: "lejer", bara: "bg-lejer", text: "text-lejer" };
}
