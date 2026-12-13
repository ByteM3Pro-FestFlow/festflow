"""Apelul la model: singurul fișier care importă `anthropic` și singurul care atinge rețeaua.

Fișierul se importă doar când agentul este pornit; cu `AGENT_ENABLED` oprit, nimic de la pornirea
API-ului nu îl atinge, deci nici `anthropic` nu se încarcă.

- `Model` este ce cere bucla: `respond(system, tools, messages) -> Reply`. Testele folosesc un
  model înregistrat (`tests/fakes.py`), niciodată pe acesta.
- Cheia o citește SDK-ul din `ANTHROPIC_API_KEY`. Codul de aici nu o citește, nu o scrie în
  jurnal, nu o păstrează și nu o întoarce.
- Cererea: modelul `claude-opus-5-5`, `max_tokens` 16000, promptul de sistem cu
  `cache_control`, uneltele, mesajele și `output_config.effort = AGENT_EFFORT`. Fără
  `temperature`, `top_p`, `top_k`, `thinking` și `tool_choice`: modelul le refuză sau nu le
  are. Cu `AGENT_FALLBACKS` (implicit pornit), cererea merge pe `beta.messages.create` cu
  `betas=["server-side-fallback-2026-07-01"]` și `fallbacks="default"`: API-ul reîncearcă singur
  un refuz pe modelul de rezervă recomandat; oprit, pe `messages.create`, fără cele două.
- `stop_reason` se citește înainte de conținut: `tool_use` și `end_turn` merg mai departe;
  `refusal` dă `ModelUnavailable("model_refused")`; orice altceva (`max_tokens`, `pause_turn`,
  un motiv necunoscut) dă `ModelUnavailable("model_incomplete")`.
- Erorile SDK-ului devin `ModelUnavailable` cu un cod, de la cea mai precisă la cea mai
  generală (tabelul `ERRORS`). Textul excepției nu ajunge nicăieri: poate purta detalii ale
  cererii. Jurnalul primește doar felul excepției și `status_code`. `ModelUnavailable` se ridică
  după blocul `except`, deci are `__cause__` și `__context__` goale: din el nu se mai ajunge la
  eroarea SDK-ului, a cărei cerere poartă cheia în antete.
- `AGENT_EFFORT` se citește la construirea modelului, fără spații și cu litere mici, și trebuie
  să fie `low`, `medium`, `high`, `xhigh` sau `max`; altfel constructorul dă `ValueError`.
- `Reply.content` este conținutul asistentului neschimbat (inclusiv blocurile de gândire), ca
  bucla să-l pună înapoi ca atare; `Reply.tool_calls` sunt blocurile `tool_use`, în ordinea lor,
  cu intrarea deja citită de SDK (`block.input`). `Reply.model` este modelul care a răspuns de
  fapt (`response.model`), poate cel de rezervă.
"""

import logging
from dataclasses import dataclass, field
from typing import Any, Protocol

import anthropic

from festflow import config

logger = logging.getLogger(__name__)

MODEL = "claude-opus-5-5"
MAX_TOKENS = 16000
MAX_RETRIES = 1
FALLBACK_BETA = "server-side-fallback-2026-07-01"
PROCESSED = frozenset({"tool_use", "end_turn"})
EFFORTS = ("low", "medium", "high", "xhigh", "max")

# De la cea mai precisă la cea mai generală: prima potrivire câștigă.
ERRORS: tuple[tuple[type[Exception], str], ...] = (
    (anthropic.AuthenticationError, "model_auth"),
    (anthropic.PermissionDeniedError, "model_forbidden"),
    (anthropic.NotFoundError, "model_not_found"),
    (anthropic.RateLimitError, "model_rate_limited"),
    (anthropic.APIStatusError, "model_error"),
    (anthropic.APITimeoutError, "model_timeout"),
    (anthropic.APIConnectionError, "model_unreachable"),
    (anthropic.AnthropicError, "model_error"),
)


class ModelUnavailable(Exception):
    """Modelul nu a dat un răspuns folosibil. Poartă doar un cod, niciodată textul unei erori."""

    def __init__(self, code: str, status_code: int | None = None) -> None:
        super().__init__(code)
        self.code = code
        self.status_code = status_code


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    input: Any


@dataclass
class Reply:
    stop_reason: str
    # Conținutul asistentului, de pus înapoi neschimbat: `{"role": "assistant", "content": ...}`.
    content: list
    tool_calls: list[ToolCall] = field(default_factory=list)
    model: str = MODEL


class Model(Protocol):
    async def respond(
        self, system: str, tools: list[dict], messages: list[dict]
    ) -> Reply: ...


def _block_field(block: Any, name: str) -> Any:
    return block.get(name) if isinstance(block, dict) else getattr(block, name, None)


def reply_from(response: Any) -> Reply:
    """`Reply` dintr-un răspuns al API-ului, după ce `stop_reason` a fost verificat."""
    stop_reason = response.stop_reason
    if stop_reason == "refusal":
        raise ModelUnavailable("model_refused")
    if stop_reason not in PROCESSED:
        raise ModelUnavailable("model_incomplete")
    content = response.content
    calls = [
        ToolCall(
            id=_block_field(block, "id"),
            name=_block_field(block, "name"),
            input=_block_field(block, "input"),
        )
        for block in content
        if _block_field(block, "type") == "tool_use"
    ]
    return Reply(stop_reason=stop_reason, content=content, tool_calls=calls, model=response.model)


def effort(value: str) -> str:
    """`AGENT_EFFORT` fără spații și cu litere mici; altă valoare decât cele permise dă `ValueError`."""
    normalised = value.strip().lower()
    if normalised not in EFFORTS:
        raise ValueError(
            f"AGENT_EFFORT trebuie să fie unul dintre {', '.join(EFFORTS)}, nu {value!r}."
        )
    return normalised


def _unavailable(error: Exception) -> ModelUnavailable:
    code = next(code for kind, code in ERRORS if isinstance(error, kind))
    status_code = getattr(error, "status_code", None)
    status_code = status_code if isinstance(status_code, int) else None
    # Doar felul și codul HTTP: mesajul excepției poate purta detalii ale cererii.
    logger.warning("Modelul nu răspunde: %s, status %s", type(error).__name__, status_code)
    return ModelUnavailable(code, status_code)


class AnthropicModel:
    """Modelul din API-ul Anthropic. `client` se dă doar în teste, ca un obiect fără rețea."""

    def __init__(self, client: Any = None) -> None:
        self._effort = effort(config.AGENT_EFFORT)
        if client is None:
            client = anthropic.AsyncAnthropic(
                timeout=config.AGENT_TIMEOUT_SECONDS, max_retries=MAX_RETRIES
            )
        self._client = client

    async def respond(self, system: str, tools: list[dict], messages: list[dict]) -> Reply:
        arguments: dict[str, Any] = {
            "model": MODEL,
            "max_tokens": MAX_TOKENS,
            "system": [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
            "tools": tools,
            "messages": messages,
            "output_config": {"effort": self._effort},
        }
        try:
            if config.AGENT_FALLBACKS:
                response = await self._client.beta.messages.create(
                    **arguments, betas=[FALLBACK_BETA], fallbacks="default"
                )
            else:
                response = await self._client.messages.create(**arguments)
        except anthropic.AnthropicError as error:
            # Eroarea se ridică după blocul `except`, nu din el: așa nu are `__context__`, iar
            # eroarea SDK-ului (cu cererea și antetele ei) nu mai este atinsă de nimic.
            unavailable = _unavailable(error)
        else:
            return reply_from(response)
        raise unavailable
