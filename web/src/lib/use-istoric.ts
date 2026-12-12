"use client";

import { useState } from "react";
import { type Esantion, adauga } from "./engagement-server";

/**
 * Istoricul ocupării pe zone, adunat din fiecare citire a serverului cât panoul e deschis.
 * O citire nouă (alt obiect) se adaugă o singură dată; fără server, istoricul rămâne gol.
 */
export function useIstoric(e: Esantion | null): Esantion[] {
  const [s, setS] = useState<{ ultim: Esantion | null; istoric: Esantion[] }>({ ultim: null, istoric: [] });
  if (e === s.ultim) return s.istoric;
  // Starea se potrivește în timpul randării, după modelul din documentația React, nu într-un efect.
  const istoric = e ? adauga(s.istoric, e) : s.istoric;
  setS({ ultim: e, istoric });
  return istoric;
}
