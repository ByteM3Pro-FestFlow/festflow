// Comutatorul secțiunii „Agent”. Se citește doar pe server, la fiecare cerere (`web/src/app/admin/page.tsx`),
// ca aceeași imagine să poată rula cu secțiunea pornită sau oprită; browserul primește doar rezultatul.
export const agentPornit = (env: Record<string, string | undefined> = process.env) => env.AGENT_UI === "1";
