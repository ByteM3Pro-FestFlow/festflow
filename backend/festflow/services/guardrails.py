"""Limitele agentului de operațiuni: ce se întâmplă cu o acțiune propusă, fără bază și fără model.

Orice comandă a agentului trece de două ori prin `check`: când este propusă și din nou chiar
înainte să plece spre simulator. Nimic altceva nu are voie să trimită o comandă. Comanda inversă
a unei anulări nu trece prin `check`: a cerut-o un om, iar simulatorul are ultimul cuvânt.

Toate funcțiile sunt pure: nu citesc ceasul, mediul sau baza și nu trimit nimic. „Acum” și
limitele vin ca argumente; doar `limits()` citește setările din `config`.

Limitele și setările lor (secundele sunt pe ceasul evenimentului, în afară de cele reale):

| Limită | Setare | Implicit |
| --- | --- | --- |
| `max_staff_per_move` | `AGENT_MAX_STAFF_PER_MOVE` | 4 |
| `min_staff_at_post["gate"]` | `AGENT_MIN_STAFF_GATE` | 1 |
| `min_staff_at_post["security"]` | `AGENT_MIN_STAFF_SECURITY` | 1 |
| `min_staff_at_post["medical"]` | `AGENT_MIN_STAFF_MEDICAL` | 1 |
| `post_cooldown_seconds` | `AGENT_POST_COOLDOWN_SECONDS` | 300 |
| `notification_target_seconds` | `AGENT_NOTIFICATION_TARGET_SECONDS` | 900 |
| `notification_window_seconds` | `AGENT_NOTIFICATION_WINDOW_SECONDS` | 3600 |
| `notifications_per_window` | `AGENT_NOTIFICATIONS_PER_WINDOW` | 6 |
| `max_gate_lanes_increase` | `AGENT_MAX_GATE_LANES_INCREASE` | 2 |
| `proposal_event_seconds` | `AGENT_PROPOSAL_EVENT_SECONDS` | 600 |
| `proposal_real_seconds` (secunde reale) | `AGENT_PROPOSAL_REAL_SECONDS` | 60 |
| `undo_event_seconds` | `AGENT_UNDO_EVENT_SECONDS` | 1800 |
| `undo_real_seconds` (secunde reale) | `AGENT_UNDO_REAL_SECONDS` | 120 |

Autonomia (`autonomy`) o hotărăște codul, după felul acțiunii:

- `move_staff` spre o poartă, o zonă sau o alee este `automatic`. Spre un incident din tablou
  de fel `medical` sau `security` este `needs_acceptance`; spre un incident de alt fel,
  `automatic`; spre un incident care nu este în tablou sau fără tablou, `needs_acceptance`.
  Spre un `poi` (pe care simulatorul îl refuză oricum) este tot `needs_acceptance`.
- `release_staff`, `set_gate_lanes`, `set_stand_servers` sunt `automatic`.
- `set_gate_open`, `set_stand_open`, `set_zone_closed`, `set_path_closed`, `notify_visitors`,
  `set_dispatcher` și orice fel necunoscut sunt `needs_acceptance`.

`route` execută singur doar o acțiune `automatic` în modul `autonomous`; restul se propune,
inclusiv în modul `off`.

`check` întoarce primul refuz, în ordinea de mai jos, sau `None`. `past` sunt acțiunile de
dinainte ale agentului în aceeași rulare, fără acțiunea verificată. Acțiunile respinse,
expirate, refuzate, eșuate sau anulate nu contează niciodată în G4–G8. `release_staff` nu este
refuzat niciodată: doar eliberează oameni.

- G1 `stale_picture`: tabloul lipsește sau nu este la zi. La a doua verificare înseamnă că lumea
  s-a mișcat cât omul s-a gândit; codul rămâne același.
- G2 `unknown_place`: un loc numit nu este în tablou: o poartă care nu este în `gates`, un `poi`
  care nu este în `stands`, un incident care nu este în `incidents` sau este `resolved` ori
  `failed`. Zonele și aleile nu se verifică. Se verifică `to` și `from` la `move_staff`,
  `gate_id`, `poi_id`, `target` și `suggest` la `notify_visitors`.
- G3 `max_staff_per_move`: `move_staff` cu `count` peste limită.
- G4 `min_staff_at_post`: `move_staff` cu `from` care ar lăsa postul sub minim. Câți sunt:
  `present` pentru rol pe rândul din `posts` cu același `place` (fel și id; 0 fără rând sau fără
  rol), minus mutările de dinainte de la același post și cu același rol care sunt `executing`
  sau `applied` după `as_of` al tabloului (au plecat, dar tabloul nu o arată încă). Minimul este
  cel din limite pentru rol; la o poartă deschisă, pentru rolul `gate`, cel mai mare dintre el și
  `gate_min_staff` al dispecerului. Trece cât rămân cel puțin minimul.
- G5 `no_staff_available`: `move_staff` fără `from` cu `count` peste cei liberi din rezervă
  (`free`; 0 fără rol) minus mutările fără `from` cu același rol, `executing` sau `applied`
  după `as_of`.
- G6 `post_cooldown`: o acțiune de dinainte, care nu este o anulare, `executing` sau `applied`,
  cu mai puțin de `post_cooldown_seconds` în urmă, a atins același lucru. Pentru `move_staff`:
  o mutare al cărei `to` sau `from` este `to` sau `from` al acesteia (fel și id; un `from` lipsă
  nu se potrivește cu nimic). Pentru celelalte: același `target_key`. La exact limita trece.
- G7 `notification_rate_limit`: `notify_visitors` când o notificare `proposed`, `executing` sau
  `applied` pentru același `target` are mai puțin de `notification_target_seconds`, sau când
  sunt deja cel puțin `notifications_per_window` asemenea notificări cu mai puțin de
  `notification_window_seconds` în urmă.
- G8 `max_gate_lanes`: `set_gate_lanes` cu `lanes` peste reperul porții plus
  `max_gate_lanes_increase`. Reperul este `effect.previous_lanes` al celei mai vechi acțiuni
  `set_gate_lanes` de dinainte pe aceeași poartă, `applied` și care nu este o anulare (cât avea
  poarta înainte ca agentul s-o atingă); fără una, `base_lanes` al porții în tablou. O acțiune
  `applied` fără `previous_lanes` nu poate fi reper și se sare. Scăderea sub `base_lanes` de
  acum nu este refuzată niciodată aici. Simulatorul primește până la 40 de culoare, deci limita
  stă în backend.

Anularea:

- `inverse`: `move_staff` se anulează cu `release_staff` cu id-ul comenzii care l-a aplicat;
  setările, cu aceeași acțiune și valoarea `previous_*` din `effect`. Fără ea, nu există inversă.
  `release_staff`, `notify_visitors` și felurile necunoscute nu au inversă.
- `undoable`: acțiunea este `applied`, are inversă, `now < undo_until`, este din rularea
  tabloului de acum și nicio acțiune mai nouă (`at >= applied_at`) `applied`, `executing` sau
  `undoing`, inclusiv inversa altei anulări, nu a schimbat același `target_key`. `move_staff` nu
  are `target_key`, deci nu este înlocuit niciodată. `later` nu conține acțiunea însăși.
- `undo_order`: acțiunile unei decizii se anulează în ordinea inversă a poziției.
- O propunere se poate accepta `max(proposal_event_seconds, proposal_real_seconds × viteză)`
  secunde pe ceasul evenimentului; cu ceasul oprit, `proposal_event_seconds`. Anularea ține
  la fel, `max(undo_event_seconds, undo_real_seconds × viteză)` de la aplicare; cu ceasul oprit,
  `undo_event_seconds`. Viteza este cea a ceasului în acel moment (secunde de eveniment pe
  secundă reală; 1 pe ceasul real).

Stările unei acțiuni trec doar pe drumurile din `TRANSITIONS`; orice altă pereche ridică
`ValueError`. Starea unei decizii este prima din `DECISION_ORDER` pe care o are o acțiune;
fără acțiuni, `noted`. `summary` scrie rândul de afișat al unei acțiuni, din cod.
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from types import MappingProxyType
from typing import Any
from uuid import UUID

from festflow import config, schemas

AUTOMATIC_KINDS = frozenset({"release_staff", "set_gate_lanes", "set_stand_servers"})
# Incidentele la care trimiterea de oameni așteaptă mereu omul.
SENSITIVE_INCIDENTS = frozenset({"medical", "security"})
ENDED_INCIDENTS = frozenset({"resolved", "failed"})
# Acțiunile care pun o pauză pe ce ating (G6).
COOLDOWN_KINDS = frozenset(
    {
        "move_staff", "set_gate_lanes", "set_gate_open", "set_stand_servers", "set_stand_open",
        "set_zone_closed", "set_path_closed", "set_dispatcher",
    }
)  # fmt: skip
# Ce a plecat sau a fost aplicat și schimbă lumea (G4–G6).
MOVED = frozenset({"executing", "applied"})
# Ce contează în limita de notificări (G7): și propunerile care așteaptă.
NOTIFIED = frozenset({"proposed", "executing", "applied"})
# Ce schimbă un loc după o acțiune deja aplicată și o face imposibil de anulat.
SUPERSEDING = frozenset({"applied", "executing", "undoing"})

TRANSITIONS: Mapping[tuple[str, str], str] = MappingProxyType(
    {
        ("proposed", "sent"): "executing",
        ("proposed", "guardrail_refused"): "refused",
        ("proposed", "rejected"): "rejected",
        ("proposed", "expired"): "expired",
        ("executing", "result_applied"): "applied",
        ("executing", "result_refused"): "refused",
        ("executing", "no_result"): "failed",
        # Rezultatul sosit târziu spune ce s-a întâmplat de fapt.
        ("failed", "result_applied"): "applied",
        ("failed", "result_refused"): "refused",
        ("applied", "undo_sent"): "undoing",
        ("undoing", "result_applied"): "undone",
        # Anularea nereușită: apelantul păstrează motivul în `undo_refusal`.
        ("undoing", "result_refused"): "applied",
        ("undoing", "no_result"): "applied",
        # Rezultatul târziu al unei comenzi inverse la care se renunțase.
        ("applied", "result_applied"): "undone",
        ("applied", "result_refused"): "applied",
    }
)
DECISION_ORDER = (
    "proposed", "executing", "undoing", "applied", "undone", "refused", "failed", "rejected",
    "expired",
)  # fmt: skip

# Cum se spune rolul după „angajat” și după „angajați”.
ROLE_WORDS = {
    "gate": ("de poartă", "de poartă"),
    "security": ("de pază", "de pază"),
    "medical": ("medical", "medicali"),
}
# Cum se numește un loc fără nume în `names`.
PLACE_NOUNS = {
    "gate": "poarta",
    "zone": "zona",
    "path": "aleea",
    "poi": "standul",
    "incident": "incidentul",
}
SUMMARY_LENGTH = 200
MESSAGE_LENGTH = 300


def _default_minimums() -> Mapping[str, int]:
    return MappingProxyType({"gate": 1, "security": 1, "medical": 1})


@dataclass(frozen=True)
class Limits:
    max_staff_per_move: int = 4
    # Pe rol (`StaffRole`).
    min_staff_at_post: Mapping[str, int] = field(default_factory=_default_minimums)
    # Toate pe ceasul evenimentului, în afară de `proposal_real_seconds` și `undo_real_seconds`.
    post_cooldown_seconds: int = 300
    # O singură notificare pentru același loc în acest interval.
    notification_target_seconds: int = 900
    notification_window_seconds: int = 3600
    notifications_per_window: int = 6
    # Cu câte culoare de bază poate crește agentul o poartă față de cât avea înainte de el.
    max_gate_lanes_increase: int = 2
    # O propunere se poate accepta cel puțin atât pe ceasul evenimentului...
    proposal_event_seconds: int = 600
    # ...și cel puțin atât în timp real.
    proposal_real_seconds: int = 60
    # O acțiune aplicată se poate anula cel puțin atât pe ceasul evenimentului...
    undo_event_seconds: int = 1800
    # ...și cel puțin atât în timp real.
    undo_real_seconds: int = 120

    def __post_init__(self) -> None:
        # Limitele nu se schimbă după ce au fost citite.
        object.__setattr__(
            self, "min_staff_at_post", MappingProxyType(dict(self.min_staff_at_post))
        )


@dataclass(frozen=True)
class Past:
    """O acțiune de dinainte a agentului în aceeași rulare, așa cum a citit-o apelantul."""

    action: schemas.Action
    # `ActionStatus`.
    status: str
    # Pe ceasul evenimentului: `applied_at` dacă îl are, altfel când a plecat comanda, altfel
    # `decided_at`.
    at: datetime
    # Adevărat pentru comanda inversă trimisă de o anulare.
    undo: bool = False
    # Ce a raportat simulatorul la aplicare (G8 citește `previous_lanes`).
    effect: schemas.CommandEffect | None = None


def limits() -> Limits:
    """Limitele din setări (`config`), citite o dată la pornire."""
    return Limits(
        max_staff_per_move=config.AGENT_MAX_STAFF_PER_MOVE,
        min_staff_at_post={
            "gate": config.AGENT_MIN_STAFF_GATE,
            "security": config.AGENT_MIN_STAFF_SECURITY,
            "medical": config.AGENT_MIN_STAFF_MEDICAL,
        },
        post_cooldown_seconds=config.AGENT_POST_COOLDOWN_SECONDS,
        notification_target_seconds=config.AGENT_NOTIFICATION_TARGET_SECONDS,
        notification_window_seconds=config.AGENT_NOTIFICATION_WINDOW_SECONDS,
        notifications_per_window=config.AGENT_NOTIFICATIONS_PER_WINDOW,
        max_gate_lanes_increase=config.AGENT_MAX_GATE_LANES_INCREASE,
        proposal_event_seconds=config.AGENT_PROPOSAL_EVENT_SECONDS,
        proposal_real_seconds=config.AGENT_PROPOSAL_REAL_SECONDS,
        undo_event_seconds=config.AGENT_UNDO_EVENT_SECONDS,
        undo_real_seconds=config.AGENT_UNDO_REAL_SECONDS,
    )


# --- Autonomie ---


def _kind(action: Any) -> str | None:
    # Un fel necunoscut nu trebuie să treacă: se citește fără să se presupună modelul.
    return getattr(action, "kind", None)


def _incident(picture: schemas.OperationsUpdate | None, id: str) -> schemas.Incident | None:
    if picture is None:
        return None
    return next((incident for incident in picture.incidents if incident.id == id), None)


def autonomy(action: schemas.Action, picture: schemas.OperationsUpdate | None) -> str:
    """`automatic` sau `needs_acceptance`, după felul acțiunii și, la incidente, după tablou."""
    kind = _kind(action)
    if kind == "move_staff":
        if action.to.kind in ("gate", "zone", "path"):
            return "automatic"
        if action.to.kind == "incident":
            incident = _incident(picture, action.to.id)
            if incident is not None and incident.kind not in SENSITIVE_INCIDENTS:
                return "automatic"
        return "needs_acceptance"
    if kind in AUTOMATIC_KINDS:
        return "automatic"
    return "needs_acceptance"


def route(autonomy: str, mode: str) -> str:
    """`execute` doar pentru o acțiune `automatic` în modul `autonomous`; altfel `propose`."""
    if mode == "autonomous" and autonomy == "automatic":
        return "execute"
    return "propose"


# --- Texte ---


def _count(number: int, singular: str, plural: str) -> str:
    """„1 minut”, „5 minute”, „20 de minute”: de la 20 în sus româna cere „de”."""
    if number == 1:
        return f"1 {singular}"
    rest = number % 100
    joint = "de " if number and (rest == 0 or rest >= 20) else ""
    return f"{number} {joint}{plural}"


def _staff(number: int, role: str) -> str:
    one, many = ROLE_WORDS.get(role, (role, role))
    return f"{_count(number, 'angajat', 'angajați')} {one if number == 1 else many}"


def _duration(seconds: int) -> str:
    if seconds % 60 == 0:
        return _count(seconds // 60, "minut", "minute")
    return _count(seconds, "secundă", "secunde")


def _clip(text: str, length: int) -> str:
    return text if len(text) <= length else text[: length - 1] + "…"


def _place(kind: str, id: str, names: Mapping[tuple[str, str], str]) -> str:
    return names.get((kind, id)) or f"{PLACE_NOUNS.get(kind, kind)} {id}"


def _refusal(code: str, message: str) -> schemas.Refusal:
    return schemas.Refusal(code=code, message=_clip(message, MESSAGE_LENGTH))


# --- Verificarea ---

Key = tuple[str, str]


def _key(place: schemas.PlaceRef | None) -> Key | None:
    return None if place is None else (place.kind, place.id)


def _named_places(action: Any) -> list[Key]:
    """Locurile pe care le numește o acțiune, în ordinea câmpurilor (G2)."""
    places = []
    for name in ("from_", "to", "target", "suggest"):
        if (key := _key(getattr(action, name, None))) is not None:
            places.append(key)
    if (gate_id := getattr(action, "gate_id", None)) is not None:
        places.append(("gate", gate_id))
    if (poi_id := getattr(action, "poi_id", None)) is not None:
        places.append(("poi", poi_id))
    return places


def _exists(picture: schemas.OperationsUpdate, place: Key) -> bool:
    kind, id = place
    if kind == "gate":
        return any(gate.gate_id == id for gate in picture.gates)
    if kind == "poi":
        return any(stand.poi_id == id for stand in picture.stands or [])
    if kind == "incident":
        incident = _incident(picture, id)
        return incident is not None and incident.state not in ENDED_INCIDENTS
    # Zonele și aleile vin din hartă și nu se verifică aici.
    return True


def _left(earlier: Past, picture: schemas.OperationsUpdate) -> bool:
    """Oamenii unei mutări de dinainte au plecat, iar tabloul nu o arată încă."""
    return earlier.status == "executing" or (
        earlier.status == "applied" and earlier.at > picture.as_of
    )


def _moves(past: Iterable[Past]) -> Iterable[tuple[Past, Any]]:
    for earlier in past:
        if _kind(earlier.action) == "move_staff":
            yield earlier, earlier.action


def _post(picture: schemas.OperationsUpdate, place: Key) -> schemas.PostStaffing | None:
    return next((post for post in picture.posts if (post.place.kind, post.place.id) == place), None)


def _minimum(picture: schemas.OperationsUpdate, place: Key, role: str, limits: Limits) -> int:
    floor = limits.min_staff_at_post.get(role, 0)
    kind, id = place
    if kind == "gate" and role == "gate":
        gate = next((gate for gate in picture.gates if gate.gate_id == id), None)
        if gate is not None and gate.open:
            floor = max(floor, picture.dispatcher.gate_min_staff)
    return floor


def _check_post(
    action: Any, picture: schemas.OperationsUpdate, past: Sequence[Past], limits: Limits
) -> schemas.Refusal | None:
    """G4: cât rămâne la postul de unde pleacă oamenii."""
    source = _key(action.from_)
    post = _post(picture, source)
    present = 0
    if post is not None:
        present = next((row.present for row in post.staff if row.role == action.role), 0)
    gone = sum(
        earlier_action.count
        for earlier, earlier_action in _moves(past)
        if _key(earlier_action.from_) == source
        and earlier_action.role == action.role
        and _left(earlier, picture)
    )
    available = present - gone
    floor = _minimum(picture, source, action.role, limits)
    if available - action.count >= floor:
        return None
    name = (post.place.name if post is not None else None) or _place(*source, {})
    can_leave = _staff(max(0, available - floor), action.role)
    return _refusal(
        "min_staff_at_post",
        f"De la {name} pot pleca acum cel mult {can_leave}, ca să rămână minimum {floor}.",
    )


def _check_pool(
    action: Any, picture: schemas.OperationsUpdate, past: Sequence[Past]
) -> schemas.Refusal | None:
    """G5: câți sunt liberi în rezervă."""
    free = next((row.free for row in picture.staff_pool if row.role == action.role), 0)
    taken = sum(
        earlier_action.count
        for earlier, earlier_action in _moves(past)
        if earlier_action.from_ is None
        and earlier_action.role == action.role
        and _left(earlier, picture)
    )
    if action.count <= free - taken:
        return None
    return _refusal(
        "no_staff_available",
        f"În rezervă sunt liberi acum {_staff(max(0, free - taken), action.role)}, "
        f"iar acțiunea cere {action.count}.",
    )


def _ends(action: Any) -> set[Key]:
    return {key for key in (_key(action.to), _key(action.from_)) if key is not None}


def _touches(earlier: Any, action: Any) -> bool:
    """G6: cele două acțiuni ating același lucru."""
    if _kind(action) == "move_staff":
        return _kind(earlier) == "move_staff" and bool(_ends(earlier) & _ends(action))
    key = target_key(action)
    return key is not None and target_key(earlier) == key


def _check_cooldown(
    action: Any, past: Sequence[Past], now: datetime, limits: Limits
) -> schemas.Refusal | None:
    cooldown = timedelta(seconds=limits.post_cooldown_seconds)
    for earlier in past:
        if (
            not earlier.undo
            and earlier.status in MOVED
            and now - earlier.at < cooldown
            and _touches(earlier.action, action)
        ):
            return _refusal(
                "post_cooldown",
                "Același loc a fost schimbat acum mai puțin de "
                f"{_duration(limits.post_cooldown_seconds)}, deci acțiunea mai așteaptă.",
            )
    return None


def _check_notifications(
    action: Any, past: Sequence[Past], now: datetime, limits: Limits
) -> schemas.Refusal | None:
    """G7: o notificare pe loc în intervalul ei și cel mult atâtea în fereastră."""
    target = _key(action.target)
    sent = [
        earlier
        for earlier in past
        if _kind(earlier.action) == "notify_visitors" and earlier.status in NOTIFIED
    ]
    same_target = timedelta(seconds=limits.notification_target_seconds)
    for earlier in sent:
        if _key(earlier.action.target) == target and now - earlier.at < same_target:
            return _refusal(
                "notification_rate_limit",
                f"Cei de la {target[1]} au primit deja o notificare în ultimele "
                f"{_duration(limits.notification_target_seconds)}.",
            )
    window = timedelta(seconds=limits.notification_window_seconds)
    recent = sum(1 for earlier in sent if now - earlier.at < window)
    if recent >= limits.notifications_per_window:
        return _refusal(
            "notification_rate_limit",
            f"În ultimele {_duration(limits.notification_window_seconds)} au plecat deja "
            f"{_count(recent, 'notificare', 'notificări')}, cât permite limita.",
        )
    return None


def _check_lanes(
    action: Any, picture: schemas.OperationsUpdate, past: Sequence[Past], limits: Limits
) -> schemas.Refusal | None:
    """G8: cu cât poate crește agentul culoarele de bază ale unei porți."""
    gate = next(gate for gate in picture.gates if gate.gate_id == action.gate_id)
    if action.lanes < gate.base_lanes:
        return None
    touched = [
        earlier
        for earlier in past
        if _kind(earlier.action) == "set_gate_lanes"
        and earlier.action.gate_id == action.gate_id
        and earlier.status == "applied"
        and not earlier.undo
        and _previous(earlier.effect, "previous_lanes") is not None
    ]
    if touched:
        baseline = min(touched, key=lambda earlier: earlier.at).effect.previous_lanes
    else:
        baseline = gate.base_lanes
    ceiling = baseline + limits.max_gate_lanes_increase
    if action.lanes <= ceiling:
        return None
    name = gate.name or _place("gate", gate.gate_id, {})
    return _refusal(
        "max_gate_lanes",
        f"La {name} pot fi cel mult {_count(ceiling, 'culoar', 'culoare')} de bază, "
        f"cu {limits.max_gate_lanes_increase} peste cele {baseline} de dinainte, "
        f"iar acțiunea cere {action.lanes}.",
    )


def check(
    action: schemas.Action,
    picture: schemas.OperationsUpdate | None,
    fresh: bool,
    past: Sequence[Past],
    now: datetime,
    limits: Limits,
) -> schemas.Refusal | None:
    """Primul refuz din G1–G8 sau `None` dacă acțiunea poate pleca. Vezi regulile de sus."""
    kind = _kind(action)
    if kind == "release_staff":
        return None
    # G1
    if picture is None or not fresh:
        return _refusal(
            "stale_picture",
            "Tabloul operațional lipsește sau nu mai este la zi, deci acțiunea nu pleacă.",
        )
    # G2
    for place in _named_places(action):
        if not _exists(picture, place):
            ended = " sau s-a încheiat" if place[0] == "incident" else ""
            noun = PLACE_NOUNS.get(place[0], place[0]).capitalize()
            return _refusal(
                "unknown_place", f"{noun} {place[1]} nu este în tabloul operațional{ended}."
            )
    if kind == "move_staff":
        # G3
        if action.count > limits.max_staff_per_move:
            return _refusal(
                "max_staff_per_move",
                "O mutare poate trimite cel mult "
                f"{_count(limits.max_staff_per_move, 'angajat', 'angajați')} deodată, "
                f"iar acțiunea cere {action.count}.",
            )
        # G4 și G5
        if action.from_ is not None:
            refusal = _check_post(action, picture, past, limits)
        else:
            refusal = _check_pool(action, picture, past)
        if refusal is not None:
            return refusal
    # G6
    if kind in COOLDOWN_KINDS:
        refusal = _check_cooldown(action, past, now, limits)
        if refusal is not None:
            return refusal
    # G7
    if kind == "notify_visitors":
        return _check_notifications(action, past, now, limits)
    # G8
    if kind == "set_gate_lanes":
        return _check_lanes(action, picture, past, limits)
    return None


# --- Anularea ---


def target_key(action: schemas.Action) -> str | None:
    """Lucrul pe care îl schimbă o setare; `None` pentru mutări, eliberări și notificări."""
    match _kind(action):
        case "set_gate_lanes":
            return f"gate:{action.gate_id}:lanes"
        case "set_gate_open":
            return f"gate:{action.gate_id}:open"
        case "set_stand_servers":
            return f"poi:{action.poi_id}:servers"
        case "set_stand_open":
            return f"poi:{action.poi_id}:open"
        case "set_zone_closed":
            return f"zone:{action.zone_id}:closed"
        case "set_path_closed":
            return f"path:{action.path_id}:closed"
        case "set_dispatcher":
            return "dispatcher"
    return None


def _previous(effect: schemas.CommandEffect | None, name: str) -> Any:
    # `False` este o valoare de dinainte bună; doar lipsa ei înseamnă „fără inversă”.
    return None if effect is None else getattr(effect, name)


def inverse(
    action: schemas.Action, command_id: UUID | None, effect: schemas.CommandEffect | None
) -> schemas.Action | None:
    """Comanda care pune la loc ce a schimbat acțiunea, sau `None` dacă nu există una."""
    kind = _kind(action)
    if kind == "move_staff":
        # Fără comanda care a aplicat-o nu există ce elibera.
        if command_id is None:
            return None
        return schemas.ReleaseStaffAction(kind="release_staff", command_id=command_id)
    builders = {
        "set_gate_lanes": ("previous_lanes", schemas.SetGateLanesAction, "gate_id", "lanes"),
        "set_stand_servers": (
            "previous_servers", schemas.SetStandServersAction, "poi_id", "servers",
        ),
        "set_gate_open": ("previous_open", schemas.SetGateOpenAction, "gate_id", "open"),
        "set_stand_open": ("previous_open", schemas.SetStandOpenAction, "poi_id", "open"),
        "set_zone_closed": ("previous_closed", schemas.SetZoneClosedAction, "zone_id", "closed"),
        "set_path_closed": ("previous_closed", schemas.SetPathClosedAction, "path_id", "closed"),
        "set_dispatcher": ("previous_enabled", schemas.SetDispatcherAction, None, "enabled"),
    }  # fmt: skip
    if kind not in builders:
        return None
    previous_name, model, place_field, value_field = builders[kind]
    previous = _previous(effect, previous_name)
    if previous is None:
        return None
    fields = {"kind": kind, value_field: previous}
    if place_field is not None:
        fields[place_field] = getattr(action, place_field)
    return model(**fields)


def undoable(
    action: schemas.Action,
    status: str,
    command_id: UUID | None,
    effect: schemas.CommandEffect | None,
    applied_at: datetime | None,
    undo_until: datetime | None,
    later: Sequence[Past],
    now: datetime,
    same_run: bool,
) -> bool:
    """Dacă acțiunea se mai poate anula acum. `later` nu conține acțiunea însăși."""
    if status != "applied" or not same_run:
        return False
    if inverse(action, command_id, effect) is None:
        return False
    if undo_until is None or not now < undo_until:
        return False
    key = target_key(action)
    if key is None:
        return True
    if applied_at is None:
        # Fără momentul aplicării nu se poate spune ce este mai nou.
        return False
    return not any(
        earlier.status in SUPERSEDING
        and earlier.at >= applied_at
        and target_key(earlier.action) == key
        for earlier in later
    )


def undo_refusal_superseded() -> schemas.Refusal:
    return _refusal(
        "superseded",
        "O acțiune mai nouă a schimbat același loc, deci aceasta nu se mai poate anula.",
    )


def undo_order(positions: Iterable[int]) -> list[int]:
    """Pozițiile acțiunilor de anulat (doar cele `undoable`), de la ultima la prima."""
    return sorted(positions, reverse=True)


def _window(event_seconds: int, real_seconds: int, speed: float, running: bool) -> timedelta:
    """Cel puțin atâtea secunde de eveniment și cel puțin atâtea reale, pe ceasul evenimentului.

    Cu ceasul oprit, ceasul evenimentului nu înaintează, deci rămân secundele de eveniment.
    """
    seconds: float = event_seconds
    if running:
        seconds = max(seconds, real_seconds * speed)
    return timedelta(seconds=seconds)


def expires_at(decided_at: datetime, speed: float, running: bool, limits: Limits) -> datetime:
    """Până când se poate accepta o propunere, pe ceasul evenimentului."""
    window = _window(limits.proposal_event_seconds, limits.proposal_real_seconds, speed, running)
    return decided_at + window


def undo_until(applied_at: datetime, speed: float, running: bool, limits: Limits) -> datetime:
    """Până când se poate anula o acțiune aplicată, pe ceasul evenimentului."""
    return applied_at + _window(limits.undo_event_seconds, limits.undo_real_seconds, speed, running)


# --- Stări ---


def next_status(current: str, event: str) -> str:
    """Starea de după un eveniment; o trecere care nu există ridică `ValueError`."""
    try:
        return TRANSITIONS[(current, event)]
    except KeyError:
        raise ValueError(f"trecere inexistentă: {current} + {event}") from None


def decision_status(action_statuses: Iterable[str]) -> str:
    present = set(action_statuses)
    return next((status for status in DECISION_ORDER if status in present), "noted")


# --- Rândul de afișat ---


def summary(action: schemas.Action, names: Mapping[tuple[str, str], str]) -> str:
    """Un rând în română, scris de cod, care spune ce face acțiunea; fără nume de oameni."""
    return _clip(_summary(action, names), SUMMARY_LENGTH)


def _summary(action: Any, names: Mapping[tuple[str, str], str]) -> str:
    def place(reference: schemas.PlaceRef) -> str:
        return _place(reference.kind, reference.id, names)

    match _kind(action):
        case "move_staff":
            staff = _staff(action.count, action.role)
            if action.from_ is not None:
                return f"Mută {staff} de la {place(action.from_)} la {place(action.to)}"
            return f"Trimite {staff} din rezervă la {place(action.to)}"
        case "release_staff":
            return f"Eliberează angajații fixați de mutarea {str(action.command_id)[:8]}"
        case "set_gate_lanes":
            gate = _place("gate", action.gate_id, names)
            if action.lanes == 1:
                return f"Lasă un culoar deschis la {gate}"
            return f"Lasă {_count(action.lanes, 'culoar', 'culoare')} deschise la {gate}"
        case "set_stand_servers":
            stand = _place("poi", action.poi_id, names)
            if action.servers == 1:
                return f"Lasă un loc de servire la {stand}"
            return f"Lasă {_count(action.servers, 'loc', 'locuri')} de servire la {stand}"
        case "set_gate_open":
            verb = "Deschide" if action.open else "Închide"
            return f"{verb} {_place('gate', action.gate_id, names)}"
        case "set_stand_open":
            verb = "Deschide" if action.open else "Închide"
            return f"{verb} {_place('poi', action.poi_id, names)}"
        case "set_zone_closed":
            verb = "Închide" if action.closed else "Redeschide"
            return f"{verb} {_place('zone', action.zone_id, names)}"
        case "set_path_closed":
            verb = "Închide" if action.closed else "Redeschide"
            return f"{verb} {_place('path', action.path_id, names)}"
        case "notify_visitors":
            text = f"Trimite o notificare celor de la {place(action.target)}"
            if action.suggest is not None:
                text += f", cu {place(action.suggest)} ca alternativă"
            return text
        case "set_dispatcher":
            verb = "Pornește" if action.enabled else "Oprește"
            return f"{verb} dispecerul simulatorului"
    return f"Acțiune necunoscută: {_kind(action)}"
