// Ora unui moment al serii, cum o arată panoul: „21:40”, pe ora României. Fără React, ca s-o poată folosi și testele
// și codul de pe server; `live.ts` o dă mai departe paginilor.
export const oraLocala = (ms: number) =>
  new Date(ms).toLocaleTimeString("ro-RO", { hour: "2-digit", minute: "2-digit", timeZone: "Europe/Bucharest" });
