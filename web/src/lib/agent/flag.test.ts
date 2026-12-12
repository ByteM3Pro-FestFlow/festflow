import assert from "node:assert/strict";
import { test } from "node:test";
import { agentPornit } from "./flag.ts";

test("secțiunea Agent există doar când AGENT_UI este exact 1", () => {
  assert.equal(agentPornit({ AGENT_UI: "1" }), true);
});

test("orice altă valoare, sau lipsa ei, lasă secțiunea oprită", () => {
  for (const valoare of [undefined, "", "0", "true", "yes", " 1", "1 ", "01", "on"]) {
    assert.equal(agentPornit({ AGENT_UI: valoare }), false, `AGENT_UI=${JSON.stringify(valoare)}`);
  }
  assert.equal(agentPornit({}), false);
});
