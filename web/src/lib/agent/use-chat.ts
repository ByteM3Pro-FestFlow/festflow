"use client";

// Conversația chatului „Întreabă agentul”, una pentru toată pagina (`chat-magazin.ts`). Modulul se încarcă doar cu
// pagina Agent, deci cu secțiunea oprită nu se creează nimic; chatul însuși se creează abia la prima folosire.
import { useSyncExternalStore } from "react";
import { CONVERSATIE_GOALA, type Conversatie } from "./chat";
import { type Chat, chatLenes, creeazaChat, transportChatBrowser } from "./chat-magazin";
import { adaugaRegula } from "./use-agent";

export const chat: Chat = chatLenes(() => {
  const c = creeazaChat(transportChatBrowser, adaugaRegula);
  // Pagina se închide sau se reîncarcă: ce e în zbor se oprește.
  window.addEventListener("pagehide", () => c.paraseste());
  return c;
});

export function useChat(): Conversatie {
  return useSyncExternalStore(chat.abonare, chat.stare, () => CONVERSATIE_GOALA);
}
