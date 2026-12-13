"""Limitele agentului de operațiuni: ce se întâmplă cu o acțiune propusă, fără bază și fără model.

Orice comandă a agentului trece de două ori prin `check`: când este propusă și din nou chiar
înainte să plece spre simulator. Nimic altceva nu are voie să trimită o comandă. Comanda inversă
a unei anulări nu trece prin `check`: a cerut-o un om, iar simulatorul are ultimul cuvânt.

Pentru apelanți: verifică și trimite câte o acțiune pe rând, sub un singur lacăt pe eveniment.
Înainte de următorul `check`, orice acțiune a cărei comandă a plecat deja este în `past` cu
starea `executing`. `past` înseamnă TOATE acțiunile agentului din rularea curentă (`run_id`), de
la începutul ei, cu `effect` pentru cele aplicate, niciodată o fereastră de timp sau doar
acțiunile unei decizii, și niciodată acțiunea verificată. Tabloul și `fresh` vin din același
`operations.Picture`, citit în aceeași tranzacție cu `past`. `shown`, `undone_at` și `released`
le calculează apelantul: regulile lui `shown` și `released` sunt la `Past`, iar `undone_at` este
`issued_at` al comenzii inverse. `released` este `True` numai pentru un `move_staff` la care o
inversă (anularea unui om sau eliberarea automată de la `undo_until`) a fost aplicată, ori
eliberarea automată a fost refuzată cu `nothing_to_release`, iar tabloul a fost primit după ce
s-a înregistrat acel rezultat și este de strict după momentul lui; altfel `False`. `past` poate
fi orice iterabil; `check` îl citește o singură dată.

Toate funcțiile sunt pure: nu citesc ceasul, mediul sau baza și nu trimit nimic. „Acum” și
limitele vin ca argumente; doar `limits()` citește setările din `config`. Momentele trebuie să
aibă fus orar; unul fără fus ridică `ValueError`.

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
| `undo_hold_seconds` | `AGENT_UNDO_HOLD_SECONDS` | 1800 |

`Limits` se verifică singură și ridică `ValueError` (niciodată `TypeError`) pentru: o valoare
care nu este un număr întreg (nici `None`, nici `True`) sau este negativă; `max_staff_per_move`
sub 1 sau peste 20, maximul din contract; `post_cooldown_seconds`, `notification_target_seconds`
sau `notification_window_seconds` zero; `notifications_per_window` sub 1 sau peste 1000;
`undo_hold_seconds` sub 1 sau sub `post_cooldown_seconds` (altfel o schimbare anulată de un om
s-ar putea repeta mai repede decât pauza obișnuită); orice durată peste 7 zile;
`max_gate_lanes_increase` peste 40; `min_staff_at_post` care nu este o mapare sau are altă
cheie decât rolurile cunoscute (`gate`, `security`, `medical`). Un rol care lipsește din
`min_staff_at_post` are minimul 1. `config` doar citește setările; `festflow/main.py` cheamă
`limits()` la import, deci o setare `AGENT_*` greșită oprește pornirea aplicației, nu prima
decizie. `Limits` este imuabilă și se poate folosi drept cheie (are `hash`).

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

Oriunde o regulă numără o comandă `executing`, una `failed` contează exact la fel, până când un
rezultat târziu o face `applied` sau `refused`: a rămas fără rezultat, dar simulatorul poate să
o fi aplicat. Așa este în G4–G8 și în `undoable`. Doar ordinea de afișare a stărilor unei decizii
(`DECISION_ORDER`) le ține separat, fiindcă nu numără nimic.

O mutare „a plecat” (G4, G5) când este `executing` sau `failed`, ori când este `applied`,
`undoing` sau `undone` și tabloul nu o arată încă: `shown` nu este exact `True`. `shown` înseamnă
că tabloul dat lui `check` arată deja rezultatul comenzii (la o acțiune `undone`, al comenzii
inverse); îl hotărăște apelantul, după regula scrisă la `Past`, iar modulul nu compară `at` cu
`as_of`.
O mutare `failed` a rămas fără rezultat, dar simulatorul poate să o fi aplicat: oamenii ei se
socotesc plecați de la postul sau din rezerva de unde au fost ceruți și nu se socotesc niciodată
arătați de tablou, până la sfârșitul rulării (sau până când rezultatul târziu o face `applied`
ori `refused`). Nicio mutare nu adaugă oameni la destinație: cei sosiți se văd doar în tablou.
O mutare anulată de un om și-a luat oamenii de la destinație: una `undoing` mereu (inversa poate
să fi fost aplicată deja), una `undone` cât tabloul nu arată eliberarea (`shown` nu este exact
`True`). Oamenii eliberați de o anulare nu se întorc neapărat la postul lor, deci până atunci
mutarea contează și ca plecată de la postul de unde a luat oamenii.
Oamenii aduși la un post de o mutare a agentului sunt fixați acolo și pleacă la eliberare:
anularea unui om sau eliberarea automată pe care backendul o trimite la `undo_until` pentru
orice mutare care nu merge la un incident și care nu trece prin `check`. Deci nu se socotesc
pentru minimul postului până când tabloul arată eliberarea: o mutare spre post `executing` sau
`failed`, `applied` cu `released` care nu este exact `True` (orice ar spune `shown`), `undoing`
sau `undone` cu `shown` care nu este exact `True`.
Acțiunile `proposed`, respinse, expirate sau refuzate nu contează niciodată în G4–G8.
`release_staff` nu este refuzat niciodată: doar eliberează oameni.

`check` întoarce primul refuz, în ordinea de mai jos, sau `None`:

- G1 `stale_picture`: tabloul lipsește sau `fresh` nu este exact `True`. La a doua verificare
  înseamnă că lumea s-a mișcat cât omul s-a gândit; codul rămâne același.
- G2 `unsupported_place`: `from` al unei mutări nu este o poartă, o zonă sau o alee (acolo stau
  angajații) sau `to` al ei este un `poi`: contractul spune că simulatorul refuză cu acest cod
  un incident ca plecare și un `poi` ca destinație. La `notify_visitors`, același cod când
  `target` nu este o zonă, o poartă sau un stand, ori când `suggest` nu este o zonă, un stand
  sau, doar pentru o țintă poartă, o poartă: contractul numește aceste feluri. Felul locului se
  verifică înainte să se caute locul în tablou. `unknown_place`: un loc numit nu este în tablou: o poartă care nu este
  în `gates` (nu ajunge să fie în `posts`), un `poi` care nu este în `stands`, un incident care
  nu este în `incidents` sau este `resolved` ori `failed`. Zonele și aleile nu se verifică. Se
  verifică `to` și `from` la `move_staff`, `gate_id`, `poi_id`, `target` și `suggest` la
  `notify_visitors`.
- G3 `max_staff_per_move`: `move_staff` cu `count` peste limită.
- G4 `min_staff_at_post`: `move_staff` cu `from` care ar lăsa postul sub minim. Câți sunt:
  `present` (nu și `en_route`) pentru rol pe rândul din `posts` cu același `place` (fel și id; 0
  fără rând sau fără rol), minus mutările plecate cu același rol de la același post și minus
  mutările plecate cu același rol fără `from`: `free` din rezervă îi cuprinde și pe cei de la un
  post peste necesar, deci acestea pot să fi plecat chiar de aici. Se scad și mutările cu
  același rol venite la acest post (`to` este postul, fel și id), cât eliberarea lor nu se vede
  (vezi mai sus): oamenii fixați de agent nu țin minimul postului. O mutare spre un incident nu
  se scade, nici dacă incidentul este la acest post. O mutare se scade o singură dată.
  Minimul este cel din limite pentru rol; la o poartă
  deschisă, pentru rolul `gate`, cel mai mare dintre el și `gate_min_staff` al dispecerului.
  Poarta se socotește deschisă și cât nu se știe cum este: `past` are o schimbare
  `set_gate_open` a ei, care nu este o inversă, `executing`, `failed` sau `undoing`, ori
  `applied` sau `undone` pe care tabloul nu o arată (`shown` nu este exact `True`). Doar minimul
  porților depinde de ceva ce agentul poate schimba: zonele și aleile au minimul din limite, de
  la standuri nu pleacă nimeni, iar `set_dispatcher` schimbă doar `enabled`, pe care minimul nu
  îl citește. Trece cât rămân cel puțin minimul.
- G5 `no_staff_available`: `move_staff` fără `from` cu `count` peste `free` din rezervă (0 fără
  rol; `pinned` nu se mai scade) minus mutările plecate fără `from` cu același rol. G5 nu scade
  o mutare nesosită care pleacă de la un post, deși `free` cuprinde și surplusul posturilor;
  atunci simulatorul refuză cu `no_staff_available`, totul sau nimic, deci nicio limită nu se
  încalcă.
- G6 `post_cooldown`: (a) pauza obișnuită: o acțiune de dinainte, care nu este o inversă,
  `executing`, `failed` sau `applied`, cu mai puțin de `post_cooldown_seconds` în urmă, a atins același
  lucru; sau (b) pauza de după anularea unui om: o acțiune care a atins același lucru este
  `undoing` (ține mereu, cât inversa nu are rezultat) sau `undone` (ține până la `undone_at` plus
  `undo_hold_seconds`; fără `undone_at` ține mereu, fiindcă nu se știe când se termină).
  `undone_at` este `issued_at` al comenzii inverse. Pauza (b) refuză, la a doua verificare, și o
  propunere pe care o acceptă un om; apelantul arată acel refuz, nu sare peste pauză. „Același
  lucru”: pentru `move_staff`, o mutare al cărei `to` sau `from` este `to` sau `from` al
  acesteia (fel și id; un `from` lipsă nu se potrivește cu nimic), iar o mutare spre un incident
  contează și ca mutare spre locul (`place`) incidentului din tablou; un incident care nu este
  în tablou sau nu are loc se potrivește doar prin id-ul lui. Pentru celelalte, același
  `target_key`: culoarele anulate ale unei porți nu opresc o mutare spre ea, iar deschiderea
  anulată a porții nu oprește schimbarea culoarelor. La exact limita trece.
- G7 `notification_rate_limit`: `notify_visitors` când o notificare `proposed`, `executing`,
  `failed` sau `applied` pentru același `target` are mai puțin de `notification_target_seconds`, sau când
  sunt deja cel puțin `notifications_per_window` asemenea notificări cu mai puțin de
  `notification_window_seconds` în urmă. Mesajul numește locul cu numele lui din tablou.
  G6 și G7 măsoară o comandă fără rezultat de la ora emiterii ei: un simulator care ar aplica o
  comandă mai târziu decât fereastra ar putea face ca două schimbări să ajungă mai aproape decât
  limita; simulatorul citește coada în fiecare secundă reală, deci într-o seară obișnuită nu se
  întâmplă.
- G8 `max_gate_lanes`: `set_gate_lanes` cu `lanes` peste reperul porții plus
  `max_gate_lanes_increase`. Reperul este `previous_lanes` al celei mai vechi schimbări
  `set_gate_lanes` a agentului pe acea poartă care a fost aplicată vreodată (nu este o inversă
  și are starea `applied`, `undoing` sau `undone`), oricât s-a schimbat lumea de atunci; la
  același `at` câștigă cea mai mică valoare. Doar fără o asemenea schimbare reperul este
  `base_lanes` al porții în tablou. Dacă cea mai veche schimbare nu are `previous_lanes`, reperul
  nu se știe și orice creștere peste `base_lanes` de acum se refuză. Scăderea sub `base_lanes`
  de acum nu se refuză niciodată aici. Simulatorul primește până la 40 de culoare, deci limita
  stă în backend.
  Schimbări în așteptare: o schimbare `set_gate_lanes` a porții, care nu este o inversă, cu
  starea `executing` sau `failed` și cu `at` cel târziu la momentul celei mai vechi schimbări
  aplicate vreodată a porții (sau fără niciuna), poate să fi fost aplicată fără ca backendul să
  o știe, iar tabloul sau `previous_lanes` al acelei schimbări poate arăta deja valoarea ei. La
  același `at` nu se știe care a ajuns prima la simulator, deci contează tot ca în așteptare.
  Cât există una, o creștere peste `base_lanes` de acum trece doar
  până la cel mai mare `lanes` dintre ele (și niciodată peste plafonul de mai sus); scăderea și
  aceeași valoare rămân permise, deci cererea se poate repeta. Când rezultatul ei sosește târziu,
  devine cea mai veche schimbare aplicată și se aplică regula reperului. O schimbare `failed` nu
  se socotește aplicată cu valoare necunoscută: ar opri și repetarea ei.
  Regula compară ora emiterii unei comenzi fără rezultat (ceasul evenimentului, din backend) cu
  `applied_at` al celor aplicate (de la simulator) și se bazează pe pauza obișnuită (G6), care
  refuză a doua schimbare de culoare pe aceeași poartă cât prima este `executing`, `failed` sau
  `applied` și are mai puțin de `post_cooldown_seconds` de la `at`, pentru ca o abatere între
  cele două ceasuri mai mică decât pauza să nu conteze.
  O primă schimbare de culoare pierdută de tot (fără rezultat până la sfârșit) ține poarta
  plafonată la valoarea ei până la sfârșitul rulării.

Ce nu se verifică aici: `set_stand_servers` nu are aici altă limită decât maximul din contract
(`servers`, cel mult 40), pe care îl ține schema acțiunii. Rolul pe care îl primește un incident
îl hotărăște simulatorul, cu refuzul lui (`unsupported_place`), nu acest modul.

Anularea:

- `inverse`: `move_staff` se anulează cu `release_staff` cu id-ul comenzii care l-a aplicat
  (fără id, nu are inversă); setările, cu aceeași acțiune și valoarea `previous_*` din `effect`.
  Fără ea, nu există inversă. `release_staff`, `notify_visitors` și felurile necunoscute nu au.
- `undoable`: acțiunea este `applied`, are inversă, `now < undo_until`, este din rularea
  tabloului de acum și nicio acțiune mai nouă (`at >= applied_at`) a agentului, care nu este o
  inversă, cu starea `executing`, `failed`, `applied` sau `undoing`, nu a schimbat același
  `target_key`.
  Când cea nouă a fost anulată (`undone`), cea veche se poate anula din nou. O setare fără
  `applied_at` nu se poate anula. `move_staff` nu are `target_key`, deci nu este înlocuit
  niciodată. `later` nu conține acțiunea însăși.
- `undo_order`: acțiunile unei decizii se anulează în ordinea inversă a poziției.
- O propunere se poate accepta `max(proposal_event_seconds, proposal_real_seconds × viteză)`
  secunde pe ceasul evenimentului; cu ceasul oprit, `proposal_event_seconds`. Anularea ține la
  fel, `max(undo_event_seconds, undo_real_seconds × viteză)` de la aplicare; cu ceasul oprit,
  `undo_event_seconds`. Viteza (secunde de eveniment pe secundă reală; 1 pe ceasul real) se taie
  la 10000; `nan`, infinit, zero sau negativ înseamnă fără prag real. Rezultatul este UTC, în
  secunde întregi (fracțiunea se taie), ca valoarea păstrată să fie cea afișată.

Stările unei acțiuni (`next_status`). Evenimentele `result_*` și `no_result` sunt ale comenzii
acțiunii; `undo_*` sunt ale comenzii ei inverse. Orice altă pereche ridică `ValueError`, deci un
rezultat repetat nu schimbă niciodată nimic. Cât acțiunea este `undoing`, apelantul trimite
`undo_refused` și `undo_no_result` doar pentru ultima inversă trimisă (`undo_command_id`);
`undo_applied` pentru oricare inversă.

| Stare | Eveniment | Starea nouă |
| --- | --- | --- |
| `proposed` | `sent` | `executing` |
| `proposed` | `guardrail_refused` | `refused` |
| `proposed` | `rejected` | `rejected` |
| `proposed` | `expired` | `expired` |
| `executing` | `result_applied` | `applied` |
| `executing` | `result_refused` | `refused` |
| `executing` | `no_result` | `failed` |
| `failed` | `result_applied` (târziu) | `applied` |
| `failed` | `result_refused` (târziu) | `refused` |
| `applied` | `undo_sent` | `undoing` |
| `undoing` | `undo_applied` | `undone` |
| `undoing` | `undo_refused` | `applied` (apelantul păstrează `undo_refusal`) |
| `undoing` | `undo_no_result` | `applied` (`undo_refusal` cu codul `no_result`) |
| `applied` | `undo_applied` (târziu) | `undone` |
| `applied` | `undo_refused` (târziu) | `applied` |
| `applied` | `undo_no_result` (repetat sau târziu) | `applied` |
| `undone` | `undo_applied`, `undo_refused`, `undo_no_result` (târziu) | `undone` |

Starea unei decizii este prima din `DECISION_ORDER` pe care o are o acțiune; fără acțiuni,
`noted`. `summary` scrie rândul de afișat al unei acțiuni, din cod.
"""

import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, fields
from datetime import UTC, datetime, timedelta
from types import MappingProxyType
from typing import Any, get_args
from uuid import UUID

from festflow import schemas

AUTOMATIC_KINDS = frozenset({"release_staff", "set_gate_lanes", "set_stand_servers"})
# Incidentele la care trimiterea de oameni așteaptă mereu omul.
SENSITIVE_INCIDENTS = frozenset({"medical", "security"})
ENDED_INCIDENTS = frozenset({"resolved", "failed"})
# Locurile de unde pot pleca angajați: posturi, nu incidente sau standuri.
POST_KINDS = frozenset({"gate", "zone", "path"})
# Locurile unde pot fi trimiși angajați: simulatorul refuză un stand ca destinație.
DESTINATION_KINDS = frozenset({"gate", "zone", "path", "incident"})
# Acțiunile care pun o pauză pe ce ating (G6).
COOLDOWN_KINDS = frozenset(
    {
        "move_staff", "set_gate_lanes", "set_gate_open", "set_stand_servers", "set_stand_open",
        "set_zone_closed", "set_path_closed", "set_dispatcher",
    }
)  # fmt: skip
# Ce a schimbat lumea de curând, sau poate să o fi schimbat (G6).
MOVED = frozenset({"executing", "failed", "applied"})
# O mutare cu aceste stări a plecat sau poate să fi plecat, orice ar arăta tabloul (G4, G5):
# una `failed` nu are rezultat, dar simulatorul poate să o fi aplicat.
LEFT = frozenset({"executing", "failed"})
# O mutare cu aceste stări a plecat, cât tabloul nu o arată încă (G4, G5).
LEFT_UNLESS_SHOWN = frozenset({"applied", "undoing", "undone"})
# Oamenii aduși la un post de o mutare cu aceste stări pot fi acolo, fixați, orice ar arăta
# tabloul (G4); o mutare `applied` se scade cât eliberarea ei nu se vede (`released`).
BROUGHT = frozenset({"executing", "failed"})
# Ce a anulat un om (G6).
UNDONE = frozenset({"undoing", "undone"})
# O schimbare cu aceste stări a fost aplicată vreodată (G8).
EVER_APPLIED = frozenset({"applied", "undoing", "undone"})
# O schimbare trimisă al cărei rezultat nu se știe: poate să fi fost aplicată (G8).
UNSETTLED = frozenset({"executing", "failed"})
# Ce contează în limita de notificări (G7): și propunerile care așteaptă.
NOTIFIED = frozenset({"proposed", "executing", "failed", "applied"})
# Ce schimbă un loc după o acțiune deja aplicată și o face imposibil de anulat.
SUPERSEDING = frozenset({"applied", "executing", "failed", "undoing"})
# O setare cu aceste stări poate avea altă valoare decât arată tabloul, orice ar spune `shown`.
SETTING_UNKNOWN = frozenset({"executing", "failed", "undoing"})
# O setare cu aceste stări are valoarea din tablou doar când tabloul o arată.
SETTING_UNLESS_SHOWN = frozenset({"applied", "undone"})
# Cui i se poate trimite o notificare și ce alternativă poate avea (contractul).
NOTIFY_KINDS = frozenset({"zone", "gate", "poi"})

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
        ("undoing", "undo_applied"): "undone",
        # Anularea nereușită: apelantul păstrează motivul în `undo_refusal`.
        ("undoing", "undo_refused"): "applied",
        ("undoing", "undo_no_result"): "applied",
        # Rezultatul târziu al unei comenzi inverse la care se renunțase.
        ("applied", "undo_applied"): "undone",
        ("applied", "undo_refused"): "applied",
        # Aceeași inversă dată drept pierdută a doua oară nu schimbă nimic.
        ("applied", "undo_no_result"): "applied",
        # Rezultatul târziu al unei prime inverse, după ce a doua a reușit.
        ("undone", "undo_applied"): "undone",
        ("undone", "undo_refused"): "undone",
        ("undone", "undo_no_result"): "undone",
    }
)
DECISION_ORDER = (
    "proposed", "executing", "undoing", "applied", "undone", "refused", "failed", "rejected",
    "expired",
)  # fmt: skip
ACTION_STATUSES = frozenset(DECISION_ORDER)

# Cum se spune rolul după „angajat” și după „angajați”.
ROLE_WORDS = {
    "gate": ("de poartă", "de poartă"),
    "security": ("de pază", "de pază"),
    "medical": ("medical", "medicali"),
}
# Cum se numește un loc fără nume.
PLACE_NOUNS = {
    "gate": "poarta",
    "zone": "zona",
    "path": "aleea",
    "poi": "standul",
    "incident": "incidentul",
}
SUMMARY_LENGTH = 200
MESSAGE_LENGTH = 300
# Cea mai lungă durată pe care o primește o limită.
LONGEST_SECONDS = 7 * 86400
# Cel mult atâtea culoare de bază primește simulatorul; o creștere mai mare nu are sens.
MOST_LANES = 40
# Rolurile din contract (`StaffRole`): singurele chei ale lui `min_staff_at_post`.
ROLES = get_args(schemas.StaffRole)
# Cel mult atâția angajați primește o comandă `move_staff` în contract.
MOST_STAFF = 20
# Peste atâtea notificări într-o fereastră, limita nu mai limitează nimic.
MOST_NOTIFICATIONS = 1000
# Peste această viteză a ceasului, pragul în timp real nu mai crește.
FASTEST = 10000


def _default_minimums() -> Mapping[str, int]:
    return MappingProxyType({"gate": 1, "security": 1, "medical": 1})


def _whole(name: str, value: Any) -> int:
    # `True` este tot un `int` în Python, dar nu este o limită.
    if type(value) is not int:
        raise ValueError(f"limita {name} trebuie să fie un număr întreg, nu {value!r}")
    if value < 0:
        raise ValueError(f"limita {name} nu poate fi negativă: {value}")
    return value


@dataclass(frozen=True)
class Limits:
    max_staff_per_move: int = 4
    # Pe rol (`StaffRole`); un rol care lipsește are minimul 1.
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
    # Cât timp după ce un om a anulat o acțiune agentul nu atinge din nou același lucru.
    undo_hold_seconds: int = 1800

    def __post_init__(self) -> None:
        if not isinstance(self.min_staff_at_post, Mapping):
            raise ValueError(
                "min_staff_at_post trebuie să fie o mapare de la rol la număr, nu "
                f"{self.min_staff_at_post!r}"
            )
        minimums = dict(self.min_staff_at_post)
        for role, value in minimums.items():
            # O cheie scrisă greșit ar lăsa rolul adevărat, pe tăcute, cu minimul implicit.
            if not isinstance(role, str) or role not in ROLES:
                raise ValueError(f"min_staff_at_post are un rol necunoscut: {role!r}")
            _whole(f"min_staff_at_post[{role!r}]", value)
        for item in fields(self):
            if item.name != "min_staff_at_post":
                _whole(item.name, getattr(self, item.name))
        if self.max_staff_per_move < 1:
            raise ValueError("max_staff_per_move trebuie să fie cel puțin 1")
        if self.max_staff_per_move > MOST_STAFF:
            raise ValueError(f"max_staff_per_move trece de {MOST_STAFF}, maximul din contract")
        for name in (
            "post_cooldown_seconds",
            "notification_target_seconds",
            "notification_window_seconds",
        ):
            if getattr(self, name) == 0:
                raise ValueError(f"{name} nu poate fi zero")
        if self.notifications_per_window < 1:
            raise ValueError("notifications_per_window trebuie să fie cel puțin 1")
        if self.notifications_per_window > MOST_NOTIFICATIONS:
            raise ValueError(f"notifications_per_window trece de {MOST_NOTIFICATIONS}")
        if self.undo_hold_seconds < 1:
            raise ValueError("undo_hold_seconds trebuie să fie cel puțin 1")
        if self.undo_hold_seconds < self.post_cooldown_seconds:
            # Altfel o schimbare anulată de un om s-ar putea repeta mai repede decât pauza.
            raise ValueError(
                "undo_hold_seconds nu poate fi mai mic decât post_cooldown_seconds "
                f"({self.undo_hold_seconds} < {self.post_cooldown_seconds})"
            )
        for item in fields(self):
            if item.name.endswith("_seconds") and getattr(self, item.name) > LONGEST_SECONDS:
                raise ValueError(f"{item.name} trece de 7 zile")
        if self.max_gate_lanes_increase > MOST_LANES:
            raise ValueError(f"max_gate_lanes_increase trece de {MOST_LANES}")
        # Limitele nu se schimbă după ce au fost citite.
        object.__setattr__(self, "min_staff_at_post", MappingProxyType(minimums))

    def __hash__(self) -> int:
        return hash(
            tuple(
                frozenset(self.min_staff_at_post.items())
                if item.name == "min_staff_at_post"
                else getattr(self, item.name)
                for item in fields(self)
            )
        )


@dataclass(frozen=True)
class Past:
    """O acțiune de dinainte a agentului în aceeași rulare, așa cum a citit-o apelantul.

    `shown` este `True` numai dacă tabloul a fost primit după ce s-a înregistrat rezultatul
    comenzii acestei acțiuni și `as_of` al lui este strict după `applied_at`. Pentru o acțiune
    `undone` se referă la comanda inversă: tabloul a fost primit după ce s-a înregistrat
    rezultatul inversei și `as_of` al lui este strict după `undone_at` și strict după
    `applied_at` al inversei, deci arată deja anularea. Pentru una `undoing` se referă tot la
    comanda acțiunii. La același moment nu se știe ce a prins tabloul. La îndoială, `False`.

    `undone_at` este momentul la care omul a cerut anularea: apelantul îl ia din `issued_at` al
    comenzii inverse. O acțiune `undone` fără el ține pauza de după anulare pentru totdeauna.

    `released` este `True` numai pentru un `move_staff` la care o inversă (anularea unui om sau
    eliberarea automată de la `undo_until`) a fost aplicată, ori eliberarea automată a fost
    refuzată cu `nothing_to_release`, iar tabloul a fost primit după ce s-a înregistrat acel
    rezultat și `as_of` al lui este strict după momentul lui. Orice altceva, și orice alt fel de
    acțiune: `False`. Se citește doar ca `is True`.
    """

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
    # Tabloul dat lui `check` arată deja rezultatul comenzii (la una `undone`, al inversei);
    # contează doar dacă este exact `True`.
    shown: bool = False
    # Pe ceasul evenimentului: când a cerut omul anularea (`issued_at` al comenzii inverse).
    undone_at: datetime | None = None
    # Tabloul arată deja eliberarea oamenilor aduși de această mutare; contează doar dacă este
    # exact `True`.
    released: bool = False


def limits() -> Limits:
    """Limitele din setări (`config`); o setare greșită ridică `ValueError`."""
    # Importul stă aici ca modulul să se poată încărca fără setări; doar `limits()` le citește.
    from festflow import config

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
        undo_hold_seconds=config.AGENT_UNDO_HOLD_SECONDS,
    )


def _aware(moment: Any, name: str) -> datetime:
    if not isinstance(moment, datetime) or moment.utcoffset() is None:
        raise ValueError(f"{name} trebuie să fie un moment cu fus orar, nu {moment!r}")
    return moment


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


def _picture_name(picture: schemas.OperationsUpdate, kind: str, id: str) -> str:
    """Numele unui loc din tablou, dacă îl are; altfel felul și id-ul lui."""
    names: dict[tuple[str, str], str] = {}
    for post in picture.posts:
        if post.place.name:
            names.setdefault((post.place.kind, post.place.id), post.place.name)
    for gate in picture.gates:
        if gate.name:
            names[("gate", gate.gate_id)] = gate.name
    for incident in picture.incidents:
        names[("incident", incident.id)] = incident.label
    return _place(kind, id, names)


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


def _check_places(action: Any, picture: schemas.OperationsUpdate) -> schemas.Refusal | None:
    """G2: locurile numite există, iar o mutare pleacă de la un post."""
    source = _key(getattr(action, "from_", None))
    if _kind(action) == "move_staff" and source is not None and source[0] not in POST_KINDS:
        # Codul din contract pentru un fel de loc care nu se potrivește comenzii.
        return _refusal(
            "unsupported_place",
            "Angajații pot pleca doar de la o poartă, o zonă sau o alee, nu de la "
            f"{_place(*source, {})}.",
        )
    if _kind(action) == "move_staff" and action.to.kind not in DESTINATION_KINDS:
        return _refusal(
            "unsupported_place",
            "Angajații pot fi trimiși doar la o poartă, o zonă, o alee sau un incident, nu la "
            f"{_place(action.to.kind, action.to.id, {})}.",
        )
    if _kind(action) == "notify_visitors":
        target = _key(action.target)
        if target[0] not in NOTIFY_KINDS:
            return _refusal(
                "unsupported_place",
                "O notificare ajunge doar la cei dintr-o zonă, de la o poartă sau de lângă un "
                f"stand, nu la {_place(*target, {})}.",
            )
        suggest = _key(action.suggest)
        # O poartă este o alternativă doar pentru cei de la altă poartă.
        if suggest is not None and (
            suggest[0] not in NOTIFY_KINDS or (suggest[0] == "gate" and target[0] != "gate")
        ):
            return _refusal(
                "unsupported_place",
                "Alternativa unei notificări este o zonă, un stand sau, pentru cei de la o "
                f"poartă, altă poartă, nu {_place(*suggest, {})}.",
            )
    for place in _named_places(action):
        if not _exists(picture, place):
            ended = " sau s-a încheiat" if place[0] == "incident" else ""
            noun = PLACE_NOUNS.get(place[0], place[0]).capitalize()
            return _refusal(
                "unknown_place", f"{noun} {place[1]} nu este în tabloul operațional{ended}."
            )
    return None


def _left(earlier: Past) -> bool:
    """Oamenii unei mutări de dinainte au plecat (sau poate au plecat), iar tabloul nu o arată."""
    if earlier.status in LEFT:
        return True
    # Doar `True` înseamnă „se vede”; orice altă valoare rămâne pe partea sigură.
    return earlier.status in LEFT_UNLESS_SHOWN and earlier.shown is not True


def _released(earlier: Past) -> bool:
    """Oamenii unei mutări anulate au plecat (sau poate au plecat) de la destinația ei."""
    if earlier.status == "undoing":
        # Inversa poate să fi fost aplicată deja; `shown` spune doar că se vede mutarea.
        return True
    return earlier.status == "undone" and earlier.shown is not True


def _pinned(earlier: Past) -> bool:
    """Oamenii aduși la post de această mutare nu se socotesc acolo: o eliberare îi ia (G4)."""
    if earlier.status in BROUGHT:
        # Poate să fi fost aplicată, iar tabloul poate să o arate deja.
        return True
    if earlier.status == "applied":
        # Eliberarea automată de la `undo_until` nu trece prin `check`; doar `True` înseamnă
        # că tabloul o arată.
        return earlier.released is not True
    return _released(earlier)


def _gone(earlier: Past, action: Any, source: Key) -> bool:
    """Oamenii acestei mutări de dinainte lipsesc (sau pot lipsi) de la post față de tablou."""
    # Mutările de la acest post și cele din rezervă, care pot să fi plecat tot de aici.
    if _key(action.from_) in (source, None) and _left(earlier):
        return True
    # Cei aduși aici de agent pleacă la eliberare (anularea unui om sau cea de la `undo_until`).
    # O mutare spre un incident nu are aici `to` egal cu postul, deci nu se scade.
    return _key(action.to) == source and _pinned(earlier)


def _open_unknown(past: Iterable[Past], gate_id: str) -> bool:
    """Agentul a deschis sau a închis poarta, iar tabloul poate să nu arate cum este acum."""
    for earlier in past:
        if (
            earlier.undo
            or _kind(earlier.action) != "set_gate_open"
            or earlier.action.gate_id != gate_id
        ):
            continue
        if earlier.status in SETTING_UNKNOWN:
            return True
        if earlier.status in SETTING_UNLESS_SHOWN and earlier.shown is not True:
            return True
    return False


def _moves(past: Iterable[Past]) -> Iterable[tuple[Past, Any]]:
    for earlier in past:
        if _kind(earlier.action) == "move_staff":
            yield earlier, earlier.action


def _post(picture: schemas.OperationsUpdate, place: Key) -> schemas.PostStaffing | None:
    return next((post for post in picture.posts if (post.place.kind, post.place.id) == place), None)


def _minimum(
    picture: schemas.OperationsUpdate, place: Key, role: str, past: Sequence[Past], limits: Limits
) -> int:
    floor = limits.min_staff_at_post.get(role, 1)
    kind, id = place
    if kind == "gate" and role == "gate":
        gate = next((gate for gate in picture.gates if gate.gate_id == id), None)
        # Cât nu se știe dacă poarta este deschisă, minimul este cel mai mare dintre cele două.
        if (gate is not None and gate.open) or _open_unknown(past, id):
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
    # Fiecare mutare se scade o singură dată, oricâte motive ar avea.
    gone = sum(
        earlier_action.count
        for earlier, earlier_action in _moves(past)
        if earlier_action.role == action.role and _gone(earlier, earlier_action, source)
    )
    available = present - gone
    floor = _minimum(picture, source, action.role, past, limits)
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
        if earlier_action.from_ is None and earlier_action.role == action.role and _left(earlier)
    )
    if action.count <= free - taken:
        return None
    return _refusal(
        "no_staff_available",
        f"În rezervă sunt liberi acum {_staff(max(0, free - taken), action.role)}, "
        f"iar acțiunea cere {action.count}.",
    )


def _ends(action: Any, picture: schemas.OperationsUpdate) -> set[Key]:
    """Locurile pe care le atinge o mutare; un incident contează și ca locul lui din tablou."""
    target = _key(action.to)
    ends = {target}
    if target[0] == "incident":
        incident = _incident(picture, target[1])
        if incident is not None and incident.place is not None:
            ends.add((incident.place.kind, incident.place.id))
    if (source := _key(action.from_)) is not None:
        ends.add(source)
    return ends


def _touches(earlier: Any, action: Any, picture: schemas.OperationsUpdate) -> bool:
    """G6: cele două acțiuni ating același lucru."""
    if _kind(action) == "move_staff":
        return _kind(earlier) == "move_staff" and bool(
            _ends(earlier, picture) & _ends(action, picture)
        )
    key = target_key(action)
    return key is not None and target_key(earlier) == key


def _check_cooldown(
    action: Any,
    picture: schemas.OperationsUpdate,
    past: Sequence[Past],
    now: datetime,
    limits: Limits,
) -> schemas.Refusal | None:
    """G6: pauza obișnuită și pauza de după anularea unui om."""
    cooldown = timedelta(seconds=limits.post_cooldown_seconds)
    for earlier in past:
        if (
            not earlier.undo
            and earlier.status in MOVED
            and now - earlier.at < cooldown
            and _touches(earlier.action, action, picture)
        ):
            return _refusal(
                "post_cooldown",
                "Același loc a fost schimbat acum mai puțin de "
                f"{_duration(limits.post_cooldown_seconds)}, deci acțiunea mai așteaptă.",
            )
    hold = timedelta(seconds=limits.undo_hold_seconds)
    for earlier in past:
        if earlier.status not in UNDONE or not _touches(earlier.action, action, picture):
            continue
        if earlier.status == "undoing":
            # Cât inversa nu are rezultat, nu se știe ce valoare are lucrul anulat.
            return _refusal(
                "post_cooldown",
                "Un om a cerut anularea unei schimbări a aceluiași loc și anularea este încă în "
                "curs, deci agentul nu îl atinge.",
            )
        if earlier.undone_at is None:
            # Fără momentul anulării nu se știe când se termină pauza.
            return _refusal(
                "post_cooldown",
                "Un om a anulat o schimbare a aceluiași loc și nu se știe când, deci agentul nu "
                "îl mai atinge.",
            )
        since = now - earlier.undone_at
        if since < hold:
            minutes = max(0, int(since.total_seconds()) // 60)
            ago = (
                f"acum {_count(minutes, 'minut', 'minute')}"
                if minutes
                else "acum mai puțin de un minut"
            )
            return _refusal(
                "post_cooldown",
                f"Un om a anulat {ago} o schimbare a aceluiași loc, iar agentul nu îl atinge "
                f"din nou timp de {_duration(limits.undo_hold_seconds)} de la anulare.",
            )
    return None


def _check_notifications(
    action: Any,
    picture: schemas.OperationsUpdate,
    past: Sequence[Past],
    now: datetime,
    limits: Limits,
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
                f"Cei de la {_picture_name(picture, *target)} au primit deja o notificare în "
                f"ultimele {_duration(limits.notification_target_seconds)}.",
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
    name = gate.name or _place("gate", gate.gate_id, {})
    changes = [
        earlier
        for earlier in past
        if _kind(earlier.action) == "set_gate_lanes"
        and earlier.action.gate_id == action.gate_id
        and not earlier.undo
    ]
    applied = [earlier for earlier in changes if earlier.status in EVER_APPLIED]
    if not applied:
        first = None
        baseline = gate.base_lanes
    else:
        first = min(earlier.at for earlier in applied)
        previous = [
            _previous(earlier.effect, "previous_lanes")
            for earlier in applied
            if earlier.at == first
        ]
        if any(value is None for value in previous):
            # Nu se știe cât avea poarta înainte de agent: nicio creștere.
            if action.lanes <= gate.base_lanes:
                return None
            return _refusal(
                "max_gate_lanes",
                f"La {name} nu se știe câte culoare de bază erau înainte de prima schimbare a "
                f"agentului, deci numărul lor nu poate crește peste cel de acum "
                f"({gate.base_lanes}).",
            )
        baseline = min(previous)
    ceiling = baseline + limits.max_gate_lanes_increase
    # Schimbările trimise cel târziu la momentul primei aplicate și rămase fără rezultat: pot să
    # fi fost aplicate, iar tabloul (sau `previous_lanes` al primei aplicate) poate arăta deja
    # valoarea lor. La același moment nu se știe care a fost prima, deci tot în așteptare este.
    pending = [
        earlier.action.lanes
        for earlier in changes
        if earlier.status in UNSETTLED and (first is None or earlier.at <= first)
    ]
    if pending:
        # Peste baza de acum se trece doar până la cea mai mare valoare deja cerută.
        cap = max(max(pending), gate.base_lanes)
        if cap < ceiling:
            if action.lanes <= cap:
                return None
            return _refusal(
                "max_gate_lanes",
                f"La {name} agentul a trimis o schimbare a culoarelor de bază care nu are încă un "
                f"rezultat cunoscut, deci până atunci pot fi cel mult "
                f"{_count(cap, 'culoar', 'culoare')} de bază, iar acțiunea cere {action.lanes}.",
            )
    if action.lanes <= ceiling:
        return None
    return _refusal(
        "max_gate_lanes",
        f"La {name} pot fi cel mult {_count(ceiling, 'culoar', 'culoare')} de bază, adică cu "
        f"cel mult {limits.max_gate_lanes_increase} peste numărul de dinaintea agentului "
        f"({baseline}), iar acțiunea cere {action.lanes}.",
    )


def check(
    action: schemas.Action,
    picture: schemas.OperationsUpdate | None,
    fresh: bool,
    past: Iterable[Past],
    now: datetime,
    limits: Limits,
) -> schemas.Refusal | None:
    """Primul refuz din G1–G8 sau `None` dacă acțiunea poate pleca. Vezi regulile de sus."""
    # `past` se citește de mai multe ori; un generator s-ar goli după prima regulă.
    past = tuple(past)
    _aware(now, "now")
    for earlier in past:
        _aware(earlier.at, "Past.at")
        if earlier.undone_at is not None:
            _aware(earlier.undone_at, "Past.undone_at")
    kind = _kind(action)
    if kind == "release_staff":
        return None
    # G1: doar `True` înseamnă la zi.
    if picture is None or fresh is not True:
        return _refusal(
            "stale_picture",
            "Tabloul operațional lipsește sau nu mai este la zi, deci acțiunea nu pleacă.",
        )
    # G2
    refusal = _check_places(action, picture)
    if refusal is not None:
        return refusal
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
        refusal = _check_cooldown(action, picture, past, now, limits)
        if refusal is not None:
            return refusal
    # G7
    if kind == "notify_visitors":
        return _check_notifications(action, picture, past, now, limits)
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
    values = {"kind": kind, value_field: previous}
    if place_field is not None:
        values[place_field] = getattr(action, place_field)
    return model(**values)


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
    # O inversă nu înlocuiește nimic: după ce omul a anulat schimbarea nouă, cea veche se poate
    # anula din nou (contractul).
    return not any(
        not earlier.undo
        and earlier.status in SUPERSEDING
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


def _speed(speed: Any) -> float:
    """Viteza ceasului pentru pragul în timp real; 0 înseamnă fără prag real."""
    if isinstance(speed, bool) or not isinstance(speed, int | float):
        raise ValueError(f"viteza ceasului trebuie să fie un număr, nu {speed!r}")
    if isinstance(speed, float) and not math.isfinite(speed):
        return 0.0
    if speed <= 0:
        return 0.0
    return float(min(speed, FASTEST))


def _window(
    moment: datetime, event_seconds: int, real_seconds: int, speed: Any, running: bool
) -> datetime:
    """Cel puțin atâtea secunde de eveniment și cel puțin atâtea reale, pe ceasul evenimentului.

    Cu ceasul oprit, ceasul evenimentului nu înaintează, deci rămân secundele de eveniment.
    Rezultatul este UTC, în secunde întregi.
    """
    _aware(moment, "momentul de pornire")
    rate = _speed(speed)
    seconds: float = event_seconds
    if running:
        seconds = max(seconds, real_seconds * rate)
    end = moment.astimezone(UTC) + timedelta(seconds=int(seconds))
    return end.replace(microsecond=0)


def expires_at(decided_at: datetime, speed: float, running: bool, limits: Limits) -> datetime:
    """Până când se poate accepta o propunere, pe ceasul evenimentului."""
    return _window(
        decided_at, limits.proposal_event_seconds, limits.proposal_real_seconds, speed, running
    )


def undo_until(applied_at: datetime, speed: float, running: bool, limits: Limits) -> datetime:
    """Până când se poate anula o acțiune aplicată, pe ceasul evenimentului."""
    return _window(applied_at, limits.undo_event_seconds, limits.undo_real_seconds, speed, running)


# --- Stări ---


def next_status(current: str, event: str) -> str:
    """Starea de după un eveniment; o trecere care nu există ridică `ValueError`."""
    try:
        return TRANSITIONS[(current, event)]
    except (KeyError, TypeError):
        raise ValueError(f"trecere inexistentă: {current} + {event}") from None


def decision_status(action_statuses: Iterable[str]) -> str:
    """Prima stare din `DECISION_ORDER` pe care o are o acțiune; `noted` fără acțiuni."""
    if isinstance(action_statuses, str):
        raise ValueError("se așteaptă stările acțiunilor, nu un singur text")
    present = set()
    for status in action_statuses:
        if status not in ACTION_STATUSES:
            raise ValueError(f"stare necunoscută a unei acțiuni: {status!r}")
        present.add(status)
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
            # Același verb și la creștere, și la scădere.
            return f"Setează {_count(action.lanes, 'culoar', 'culoare')} de bază la {gate}"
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
