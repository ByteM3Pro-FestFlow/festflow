"""Modelul chatului: `ChatModel`, ce cere conversația, și `AnthropicChatModel`, singura lui
implementare care atinge rețeaua.

- `anthropic` se încarcă abia când `AnthropicChatModel` își construiește clientul sau răspunde;
  fișierul se poate importa fără SDK, iar `festflow.main` nu îl atinge.
- Cheia o citește SDK-ul din `ANTHROPIC_API_KEY`. Codul de aici nu o citește, nu o scrie în
  jurnal, nu o păstrează și nu o întoarce.
- Fișierul se importă doar din `agent_chat.build_model`; `Text`, `Final` și `ToolCall` stau în
  `agent_chat`.
- `turn(system, tools, messages)` dă bucățile de text (`Text`) pe măsură ce sosesc, apoi exact un
  `Final`: `stop_reason`, conținutul asistentului de pus înapoi NESCHIMBAT și apelurile de unelte
  `(id, name, input)`, cu `input` deja citit de SDK. `stop_reason` îl verifică cine cheamă,
  înainte să ruleze ceva.
- Cererea: modelul `claude-opus-5-5`, `max_tokens` 8000, promptul de sistem cu `cache_control`,
  uneltele (fiecare cu `eager_input_streaming`), mesajele și `output_config.effort`. Fără
  `temperature`, `top_p`, `top_k`, `thinking`, `tool_choice` și fără modelul de rezervă.
- Erorile SDK-ului devin `ModelUnavailable` (aceeași clasă și același tabel `ERRORS` ca bucla din
  `agent_model.py`), și una sosită în mijlocul fluxului. Textul excepției nu ajunge nicăieri;
  jurnalul primește doar felul ei și `status_code`. `ModelUnavailable` se ridică după blocul
  `except`, deci nu duce la eroarea SDK-ului (`__cause__` și `__context__` goale).
- Un `ValueError` al iteratorului (o intrare de unealtă pe care SDK-ul nu a putut-o citi deloc)
  trece mai departe neschimbat: conversația cere încă o dată același pas.
- La ieșirea din generator (și când clientul pleacă), `async with` închide fluxul modelului.
"""

import logging
from collections.abc import AsyncIterator
from typing import Any, Protocol

from festflow import config
from festflow.services.agent_chat import Final, Text, ToolCall
from festflow.services.agent_model import ERRORS, MODEL, ModelUnavailable, effort

logger = logging.getLogger(__name__)

MAX_TOKENS = 8000
MAX_RETRIES = 1


class ChatModel(Protocol):
    def turn(
        self, system: str, tools: list[dict], messages: list[dict]
    ) -> AsyncIterator[Text | Final]: ...


def _unavailable(error: Exception) -> ModelUnavailable:
    import anthropic  # deja încărcat: eroarea vine de la el

    code = next(code for name, code in ERRORS if isinstance(error, getattr(anthropic, name)))
    status_code = getattr(error, "status_code", None)
    status_code = status_code if isinstance(status_code, int) else None
    # Doar felul și codul HTTP: mesajul excepției poate purta detalii ale cererii.
    logger.warning("Modelul nu răspunde în chat: %s, status %s", type(error).__name__, status_code)
    return ModelUnavailable(code, status_code)


def _field(block: Any, name: str) -> Any:
    return block.get(name) if isinstance(block, dict) else getattr(block, name, None)


def _final(message: Any) -> Final:
    calls = [
        ToolCall(id=_field(block, "id"), name=_field(block, "name"), input=_field(block, "input"))
        for block in message.content
        if _field(block, "type") == "tool_use"
    ]
    return Final(stop_reason=message.stop_reason, content=message.content, tool_calls=calls)


class AnthropicChatModel:
    """Modelul din API-ul Anthropic. `client` se dă doar în teste, ca un obiect fără rețea."""

    def __init__(self, client: Any = None) -> None:
        # O valoare pe care bucla n-ar primi-o devine `low`: chatul nu oprește pornirea.
        try:
            self._effort = effort(config.AGENT_EFFORT)
        except ValueError:
            self._effort = "low"
        if client is None:
            import anthropic  # SDK-ul se încarcă abia aici, nu la importul fișierului

            client = anthropic.AsyncAnthropic(
                timeout=config.AGENT_TIMEOUT_SECONDS, max_retries=MAX_RETRIES
            )
        self._client = client

    async def turn(
        self, system: str, tools: list[dict], messages: list[dict]
    ) -> AsyncIterator[Text | Final]:
        import anthropic  # cu un client dat din afară (teste), SDK-ul se încarcă aici

        try:
            async with self._client.messages.stream(
                model=MODEL,
                max_tokens=MAX_TOKENS,
                system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
                tools=tools,
                messages=messages,
                output_config={"effort": self._effort},
            ) as stream:
                async for text in stream.text_stream:
                    yield Text(text)
                message = await stream.get_final_message()
        except anthropic.AnthropicError as error:
            # Ridicată după blocul `except`, nu din el: fără `__context__` spre eroarea SDK-ului.
            unavailable = _unavailable(error)
        else:
            yield _final(message)
            return
        raise unavailable
