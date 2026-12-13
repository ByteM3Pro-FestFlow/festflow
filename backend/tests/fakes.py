"""Un model înregistrat pentru testele agentului: răspunsuri scrise dinainte, fără rețea.

`FakeModel` dă, la fiecare apel, următorul element din scenariu: un `Reply` sau o excepție, care
se ridică. Păstrează o copie a fiecărei cereri, ca testele să vadă ce a primit modelul exact în
momentul apelului, chiar dacă bucla schimbă apoi lista de mesaje.

Un răspuns înregistrat are forma unuia adevărat: `reply` construiește un `BetaMessage` din
blocurile SDK-ului (`anthropic.types.beta`) și îl trece prin `reply_from`, aceeași funcție ca
modelul adevărat, deci `Reply.content` ține obiecte ale SDK-ului, nu dicționare. Un
`stop_reason` pe care modelul adevărat nu îl folosește (`refusal`, `max_tokens`, `pause_turn`,
unul necunoscut) nu dă niciodată un `Reply`: `reply` întoarce atunci `ModelUnavailable`-ul pe
care l-ar ridica modelul adevărat, iar `FakeModel` îl ridică la rândul lui. Și un `Reply` scris
de mână trece prin `reply_from` înainte să fie dat buclei.
"""

import copy
import json
from dataclasses import dataclass
from typing import Any

from anthropic.types.beta import (
    BetaMessage,
    BetaTextBlock,
    BetaThinkingBlock,
    BetaToolUseBlock,
    BetaUsage,
)

from festflow.services.agent_model import MODEL, ModelUnavailable, Reply, ToolCall, reply_from


@dataclass(frozen=True)
class Request:
    system: str
    tools: list[dict]
    messages: list[dict]


def call(name: str, arguments: dict[str, Any], id: str | None = None) -> ToolCall:
    return ToolCall(id=id or f"toolu_{name}", name=name, input=arguments)


def message(
    *calls: ToolCall,
    text: str | None = None,
    thinking: bool = True,
    stop_reason: str | None = None,
    model: str = MODEL,
) -> BetaMessage:
    """Un răspuns al API-ului, cu blocurile SDK-ului: gândirea, textul, apoi apelurile.

    Ca SDK-ul, care nu validează răspunsurile, mesajul se construiește fără validare
    (`model_construct`), deci primește și un `stop_reason` necunoscut.
    """
    content: list[Any] = []
    if thinking:
        content.append(BetaThinkingBlock(type="thinking", thinking="", signature="semnătură"))
    if text is not None:
        content.append(BetaTextBlock(type="text", text=text))
    content += [
        BetaToolUseBlock(type="tool_use", id=item.id, name=item.name, input=item.input)
        for item in calls
    ]
    if stop_reason is None:
        stop_reason = "tool_use" if calls else "end_turn"
    return BetaMessage.model_construct(
        id="msg_inregistrat",
        type="message",
        role="assistant",
        content=content,
        model=model,
        stop_reason=stop_reason,
        stop_sequence=None,
        usage=BetaUsage(input_tokens=0, output_tokens=0),
    )


def reply(
    *calls: ToolCall,
    text: str | None = None,
    thinking: bool = True,
    stop_reason: str | None = None,
    model: str = MODEL,
) -> Reply | ModelUnavailable:
    """Răspunsul modelului adevărat la `message(...)`: un `Reply` sau `ModelUnavailable`.

    `ModelUnavailable` se întoarce, nu se ridică, ca să poată sta în scenariul unui `FakeModel`,
    care îl ridică atunci când îi vine rândul.
    """
    response = message(*calls, text=text, thinking=thinking, stop_reason=stop_reason, model=model)
    try:
        return reply_from(response)
    except ModelUnavailable as unavailable:
        return unavailable


def _plain(value: Any) -> Any:
    # Blocurile SDK-ului, ca dicționare; restul, ca text.
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json", exclude_none=True)
    return str(value)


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
            [request.__dict__ for request in self.requests], ensure_ascii=False, default=_plain
        )

    async def respond(self, system: str, tools: list[dict], messages: list[dict]) -> Reply:
        self.requests.append(Request(system, copy.deepcopy(tools), copy.deepcopy(messages)))
        if not self.script:
            raise AssertionError("Modelul înregistrat a fost chemat de mai multe ori decât în scenariu")
        step = self.script.pop(0)
        if isinstance(step, BaseException):
            raise step
        # Aceeași verificare ca modelul adevărat: un `stop_reason` nefolosibil ridică
        # `ModelUnavailable`, oricum a fost scris pasul.
        return reply_from(step)
