"""Un model înregistrat pentru testele agentului: răspunsuri scrise dinainte, fără rețea.

`FakeModel` dă, la fiecare apel, următorul element din scenariu: un `Reply` sau o excepție, care
se ridică. Păstrează o copie a fiecărei cereri, ca testele să vadă ce a primit modelul exact în
momentul apelului, chiar dacă bucla schimbă apoi lista de mesaje.
"""

import copy
import json
from dataclasses import dataclass
from typing import Any

from festflow.services.agent_model import MODEL, Reply, ToolCall


@dataclass(frozen=True)
class Request:
    system: str
    tools: list[dict]
    messages: list[dict]


def call(name: str, arguments: dict[str, Any], id: str | None = None) -> ToolCall:
    return ToolCall(id=id or f"toolu_{name}", name=name, input=arguments)


def reply(*calls: ToolCall, text: str | None = None, model: str = MODEL) -> Reply:
    """Un răspuns cu blocurile unui răspuns adevărat: gândirea, textul, apoi apelurile."""
    content: list[dict[str, Any]] = [{"type": "thinking", "thinking": "", "signature": "semnătură"}]
    if text is not None:
        content.append({"type": "text", "text": text})
    content += [
        {"type": "tool_use", "id": item.id, "name": item.name, "input": item.input}
        for item in calls
    ]
    return Reply(
        stop_reason="tool_use" if calls else "end_turn",
        content=content,
        tool_calls=list(calls),
        model=model,
    )


class FakeModel:
    def __init__(self, *script: Reply | BaseException) -> None:
        self.script = list(script)
        self.requests: list[Request] = []

    @property
    def calls(self) -> int:
        return len(self.requests)

    def received(self) -> str:
        """Tot ce a primit modelul, ca un singur text (pentru testele de confidențialitate)."""
        return json.dumps(
            [request.__dict__ for request in self.requests], ensure_ascii=False, default=str
        )

    async def respond(self, system: str, tools: list[dict], messages: list[dict]) -> Reply:
        self.requests.append(Request(system, copy.deepcopy(tools), copy.deepcopy(messages)))
        if not self.script:
            raise AssertionError("Modelul înregistrat a fost chemat de mai multe ori decât în scenariu")
        step = self.script.pop(0)
        if isinstance(step, BaseException):
            raise step
        return step
