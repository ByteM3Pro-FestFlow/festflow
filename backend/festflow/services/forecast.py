"""Prognoza orelor de vârf: curba din preferințe, corecția cu ETA, cardurile pe artist, sosirile.

Totul se calculează la citire, din preferințe, din vizitele derivate (`visits.py`) și din
evenimentele `approach`, puse în ordinea în care s-au întâmplat. Un eveniment întârziat sau sosit
în altă ordine corectează deci singur cifrele, inclusiv pe cele ale intervalelor trecute.

Cine intră în cifre: doar telefoanele cu bilet la eveniment. Publicul de promenadă nu are
preferințe și nici ETA.

Regulile din `docs/02-indicatori-si-prognoza.md`:
- Fereastra unui telefon, pentru o seară: de la `ARRIVE_BEFORE` înainte de începutul primului
  favorit din seara aceea până la `STAY_AFTER` după sfârșitul ultimului. „Primul” și „ultimul”
  sunt după oră, nu după ordinea preferinței.
- Curbele numără telefoanele cu bilet aflate în perimetru la sfârșitul fiecărui interval.

Regulile pe care documentația le lasă deschise, hotărâte aici:
- **Rata de prezență de bază** (`BASE_ATTENDANCE`, 0,9): cât se numără un telefon care nu a dat
  încă niciun semnal. Este o valoare de pornire, nu una măsurată. Se aplică și curbei prezise,
  care este deci suma ferestrelor înmulțită cu rata: înaintea primului semnal, curba corectată
  este egală cu cea prezisă, iar orice diferență de după vine din ce s-a întâmplat.
  La o cifră parțială, `devices` sunt telefoanele pe care se sprijină, iar `people` suma ponderată.
- **Starea unui telefon** la un moment dat, din semnalele serii (de la `SIGNALS_FROM` înainte de
  începutul ei):
  - înăuntru: are o vizită deschisă în perimetru;
  - pe drum: ultimul lui semn este un `approach`, trimis după ultima ieșire. Ora sosirii este ora
    semnalului plus `eta_seconds`, trecute pe ceasul evenimentului; fără `eta_seconds`, distanța
    împărțită la `FALLBACK_SPEED_MPS`. O oră de sosire deja trecută înseamnă „sosește acum”. După
    `ETA_GRACE` de la ora sosirii fără nicio intrare, semnalul nu mai spune nimic și telefonul nu
    mai intră în nicio stare;
  - neplecat: niciun semnal;
  - plecat: a fost în perimetru și a ieșit, sau a tăcut peste pragul din `visits.py`.
- **Un telefon care a intrat și a plecat** nu mai este așteptat în seara aceea și nu intră în
  nicio stare de pe carduri. Un `approach` nou îl pune din nou pe drum, o intrare nouă, înăuntru.
- **Cât rămâne cineva.** Cel dinăuntru și cel de pe drum se numără integral, de la sosire până
  la sfârșitul ferestrei lor. Cine nu are fereastră sau a depășit-o mai este numărat `LINGER`
  (30 de minute) de acum, respectiv de la sosire: prognoza pentru viitorul apropiat nu coboară
  sub cei măsurați înăuntru, minus cei a căror fereastră se termină.
- **Neplecatul** se numără cu rata de bază, de la `ARRIVE_BEFORE` înaintea următorului favorit
  care nu a început încă (dar nu mai devreme de acum) până la sfârșitul ferestrei. Cine nu mai
  are niciun favorit de prins nu mai este așteptat.
- **Un bilet fără favoriți** în seara cerută nu are fereastră: lipsește din curba prezisă și, cât
  nu a dat niciun semnal, din cea corectată. Odată pe drum sau înăuntru se numără după regula de
  mai sus, iar în curba măsurată intră ca orice telefon cu bilet.
- **Grupuri mici de ferestre.** O fereastră intră în curba prezisă, în sosirile prezise și, cât
  telefonul nu a dat niciun semnal, în cele corectate doar dacă, printre ferestrele numărate,
  cel puțin 10 sunt în aceeași celulă de sosire cu ea și cel puțin 10 pleacă în același
  interval (`_mark_groups`). Celula este fie interiorul unui interval, `(ends[i-1], ends[i])`,
  fie un singur moment de margine: `starts_at` sau sfârșitul unui interval. O treaptă a curbei
  ține ferestrele din `(ends[i-1], ends[i]]`, deci un interior și marginea care îl închide, iar
  sosirile unui interval pe cele din `[starts_i, ends_i)`, deci marginea care îl deschide și
  interiorul: orice diferență dintre cifrele arătate este făcută din celule și din grupuri de
  plecare de 0 sau de cel puțin 10 ferestre. Un grup mai mic ar face o treaptă cât el și s-ar
  afla din diferența dintre două puncte ale curbei sau dintre curbă și sosiri, deși cardul și
  sosirile lui sunt ascunse. Ferestrele care încep înaintea serii nu intră în sosiri și sunt
  celule ale lor: cele care mai sunt la primul punct al curbei (prezența de acolo minus
  sosirile primului interval) și cele plecate până atunci; la fel cele care încep după
  `ends_at`. O celulă sub 10 lipsește din curbe; aceste reguli de grup sunt singura schimbare
  din afara sosirilor adusă de tăierea lor la marginile serii (#292). O fereastră ține cel puțin
  `ARRIVE_BEFORE` plus `STAY_AFTER`, mai mult decât un interval, deci nu începe și nu se încheie
  între aceleași două puncte. După primul semnal, telefonul se numără din ce s-a măsurat.
  Curba măsurată și partea din cea corectată care vine din semnale sunt, ca seria din
  `visitor-split`, intrări minus ieșiri: diferența dintre două puncte nu este un grup anume.
- **„Corectat” pentru un interval trecut** este ultima prognoză de dinaintea sfârșitului lui,
  adică ce se credea chiar la sfârșit: cei dinăuntru, cei cu ETA deja trecut (de cel mult
  `ETA_GRACE`) și neplecații aflați în fereastră. Se reface din ce se știe acum despre acel
  moment, deci nu se schimbă după închiderea intervalului decât prin evenimente sosite târziu
  și prin regula de tăcere din `visits.py`: o vizită fără ieșire se încheie retroactiv la
  ultimul semnal când telefonul tace peste prag, iar telefonul dispare din intervalele de după.
  Pentru intervalul în curs și pentru cele viitoare, este prognoza de acum.
- **Sosirile** sunt intrările în perimetru. Cele prezise sunt începuturile ferestrelor, cu rata
  de bază. Un interval `[starts_at, ends_at)` numără doar ce cade în el (#292): o intrare
  măsurată sau un început de fereastră dinaintea serii ori de la sfârșitul ei încolo nu ține de
  niciun interval. Cine a intrat înaintea serii este totuși înăuntru: prezența, cardurile și
  `next_15m`–`next_60m` nu se schimbă.
- **Sosirile măsurate** sunt intrările din fiecare interval; `devices` sunt telefoane distincte
  pe interval, deci cine iese și reintră apare în ambele. O reintrare în seară a unui telefon
  intrat înaintea ei este sosirea intervalului ei, ca în referința simulatorului
  (`expected.py`), care numără vizitele începute în interval.
- **Sosirile corectate** ale unui interval sunt telefoanele intrate în el (exact cele din seria
  măsurată, cu reintrări cu tot) reunite cu cele așteptate acum în el: cine nu este înăuntru,
  pe drum după ETA sau neplecat după fereastra lui numărată. Un telefon se numără o dată pe
  interval. Într-un interval încheiat, corectatul este deci măsuratul, telefon cu telefon; cele
  două diferă doar prin cei încă așteptați. Seria adunată numără, ca cea măsurată, o dată pe
  interval pe cine iese și reintră. Cel așteptat înaintea serii (pe drum cu ETA înainte de
  `starts_at`, sau neplecat cu fereastra numărată începută înainte) nu a intrat încă: în seria
  de sosiri momentul lui este cel mai devreme `starts_at`, deci ține de primul interval, așa cum
  un ETA trecut înseamnă „sosește acum”. Prezența, cardurile și `next_15m`–`next_60m` îl numără
  de la momentul lui. Odată intrat înaintea serii, nu mai este sosirea niciunui interval
  (tăierea privește intrările măsurate) și este înăuntru, în grupul celor intrați devreme.
- **Cardul unui concert început** rămâne la starea de la ora de start, cu tot cu
  `expected_at_start` (cei dinăuntru, cei de pe drum la timp și neplecații cu rata de bază).
  Acolo `inside` este egal cu `actual_at_start`.
- **Cifre ascunse.** Fiecare cifră se ascunde după numărul ei de telefoane. Curba măsurată se
  ascunde în plus când partea de promenadă de la același moment este ascunsă, ca în
  `visitor-split`: altfel s-ar afla prin scădere din total.
- **Sosiri ascunse în plus.** Într-un interval în care sosirile măsurate au 1–9 telefoane, se
  ascund și cele corectate: în intervalul în curs, corectatul minus `next_15m` le-ar da pe cele
  măsurate. Tot în intervalul în curs, corectatul se ascunde când cei așteptați în el și
  neintrați în el sunt 1–9: ar fi corectatul minus măsuratul. Cei intrați înaintea serii și
  aflați înăuntru la primul punct al curbei măsurate (sfârșitul primului interval sau acum, care
  vine întâi) sunt un grup al lor: prezența de acolo minus sosirile primului interval i-ar da pe
  ei. Dacă sunt 1–9, sosirile măsurate și corectate ale primului interval se ascund, oricare ar
  fi cifra lor. Diferența dintre două puncte ale curbei măsurate rămâne, ca mai sus, intrări
  minus ieșiri. Înaintea serii, primul punct al curbei corectate minus sosirile corectate ale
  primului interval este făcut din trei grupuri: cei dinăuntru acum numărați la primul punct,
  cei așteptați exact la sfârșitul primului interval (sunt în treapta lui, dar în sosirile
  următorului) și cei așteptați în primul interval fără să mai fie numărați la sfârșitul lui
  (ajunși cu cel puțin `LINGER` înainte, sau cu fereastra încheiată până atunci). Dacă unul
  dintre ele are 1–9 telefoane, sosirile corectate ale primului interval se ascund.
- **Inelele de distanță** (`/approach-rings`) numără aceleași telefoane „pe drum” ca prognoza,
  la `now`, după distanța ultimului lor `approach`. Inelul este cel mai mic prag din
  `approach_thresholds_m` care este cel puțin cât distanța: un semnal de la 2.950 m ține de
  inelul de 3.000. Un telefon aflat dincolo de cel mai depărtat prag rămâne pe drum în prognoză,
  dar nu este în niciun inel. `arriving_15m` are regula lui `next_15m`: ora sosirii înainte de
  `now` plus 15 minute, deci exact 15 minute nu intră. După sfârșitul serii nu mai este nimeni
  pe drum spre ea. O marionetă aflată pe drum apare cu nume și cu timpul rămas până la sosire
  (zero când ora a trecut); în cifre se numără ca orice telefon.
- **Cifre ascunse pe inele.** Inelele adunate dau totaluri care se văd și în altă parte:
  `next_15m` din sosiri și punctul curent al curbei corectate. Un singur inel ascuns s-ar afla
  deci prin scădere. De aceea, când exact un inel are 1–9 telefoane, se ascunde și inelul
  vizibil, diferit de zero, cu cele mai puține telefoane (la egalitate, cel mai depărtat): din
  total rămâne doar suma celor două. Cu două sau mai multe inele ascunse, suma lor nu spune
  nimic despre unul anume. `arriving_15m` se ascunde când are 1–9 telefoane, când restul
  inelului (`on_the_way` minus `arriving_15m`) are 1–9, fiindcă s-ar afla prin scădere, și când
  `on_the_way` este ascuns și sosesc telefoane, fiindcă l-ar da de gol. Apoi aceeași regulă
  între inele: dacă a rămas un singur `arriving_15m` ascuns, se ascunde și cel mai mic vizibil.
- **Intrarea spre care vine un telefon** (zonele de apropiere, #103). Regulile sunt numerotate ca
  în tichet; cifrele apar doar cu `APPROACH_ZONES_ENABLED` și doar dacă harta are cel puțin o
  zonă de apropiere. Altfel răspunsurile sunt cele de dinainte.
  N2. Doar pentru un telefon pe drum (`Guest.state(now) == ON_THE_WAY`). Intrarea lui este
      `gate_id` al zonei numite de ULTIMUL lui `approach` cu zonă păstrată, dintre semnalele
      serii trimise după ultima ieșire și până la `now`, în ordinea momentului (aceleași semnale
      și aceeași ordine ca pentru inel și ETA). Un `approach` de după, fără zonă, schimbă inelul
      și păstrează intrarea; unul care numește altă zonă schimbă intrarea. Fără un asemenea
      semnal, telefonul nu are intrare. O zonă care duce spre o poartă care nu este intrare în
      complex a evenimentului (perimetrul, fără intrarea personalului) nu dă nicio intrare.
  N3. `gates` pe `/approach-rings`: câte un element pentru fiecare intrare în complex spre care
      duce cel puțin o zonă de apropiere din hartă, în ordinea porților din hartă. `on_the_way`
      numără telefoanele pe drum aflate pe un inel (cel de dincolo de ultimul inel nu este pe
      niciun inel și la nicio intrare) a căror intrare este aceasta, prin `_estimate`, cu
      aceiași factori ca inelele.
  N4. **Cifre ascunse pe intrări.** `on_the_way` se ascunde la TOATE intrările când: o intrare
      are 1–9 telefoane; telefoanele de pe inele fără intrare sunt 1–9 în total; pe un inel,
      cele fără intrare sunt 1–9; sau un inel are `on_the_way` ascuns (după regula
      complementului) și telefoanele cu intrare nu sunt zero. Zero se arată zero. Inelele nu se
      schimbă: aceleași cifre și aceeași ascundere, cu sau fără zone.
  Numărătoarea pe intrări și ascunderea sunt funcții pure: `Guest.gate`, `_rings`,
  `_gates_hidden`. `/gate-staffing` citește de aici, dintr-un singur calcul
  (`get_arrivals_and_gates`), `next_15m` și sosirile pe intrări, împreună cu suma `arriving_15m`
  a inelelor, dacă vreunul e ascuns și câți de pe inele, fără intrare, nu sosesc în 15 minute,
  cu regulile N5–N6 la începutul fișierului `gate_staffing.py`.
- **Scalarea** trece doar prin `_factors`: factorul publicului cu bilet din seara cerută, așa cum
  este acum, aplicat tuturor intervalelor, și celor trecute, ca în `visitor-split`. Cât porțile
  nu au numărat destul, factorul este 1; când apare, toate cele trei curbe cresc împreună.
"""

import asyncio
import time
from bisect import bisect_left, bisect_right
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from fractions import Fraction
from itertools import accumulate
from uuid import UUID

from sqlalchemy import Row, select
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from festflow import config, schemas
from festflow.errors import not_found
from festflow.models import (
    Artist,
    Device,
    Event,
    LocationEvent,
    Performance,
    Preference,
    Ticket,
)
from festflow.services import content, estimates, figures, sensors
from festflow.services.clock import Clock
from festflow.services.figures import INTERVAL, Snapshot
from festflow.services.visits import Visit, until

# Fereastra din preferințe. Valori de pornire; se vor schimba din admin.
ARRIVE_BEFORE = timedelta(minutes=30)
STAY_AFTER = timedelta(minutes=20)
# Cât se numără un telefon cu bilet care nu a dat niciun semnal. Fracție, ca jumătățile să se
# rotunjească la fel indiferent de ordinea adunării.
BASE_ATTENDANCE = Fraction(9, 10)
# Cât mai este crezut un ETA după ora la care telefonul trebuia să ajungă.
ETA_GRACE = timedelta(minutes=30)
# De când contează semnalele pentru o seară: urmărirea de la distanță începe cu câteva ore înainte.
SIGNALS_FROM = timedelta(hours=4)
# Viteza medie pe drum, pentru un `approach` fără `eta_seconds`: 36 km/h.
FALLBACK_SPEED_MPS = 10
# Cât mai este numărat cine este înăuntru fără fereastră sau după ea.
LINGER = timedelta(minutes=30)
NEXT = (timedelta(minutes=15), timedelta(minutes=30), timedelta(minutes=60))
# Fereastra lui `arriving_15m` de pe inele: aceeași ca a lui `next_15m`.
RING_AHEAD = NEXT[0]
# Panoul cere sosirile și prognoza deodată, la două secunde: se calculează o singură dată.
SHARED_SECONDS = 1.0

INSIDE, ON_THE_WAY, NOT_DEPARTED, GONE = range(4)


def _factors(snapshot: Snapshot, night: Row) -> estimates.Factors:
    """Singurul loc din care prognoza ia factorul de scalare: cel al serii cerute, ca la
    `visitor-split`. Fără citiri de la porți este 1, iar cifrele sunt un indice relativ."""
    if night.evening == snapshot.night.evening:
        return sensors.factors(snapshot.scaling)
    return sensors.factors(
        figures._scaling(
            snapshot.gates, snapshot.phones, snapshot.perimeter_id, night, snapshot.clock.now
        )
    )


@dataclass
class Guest:
    """Un telefon cu bilet: favoriții din seara cerută și semnalele lui, în ordinea orei."""

    virtual: bool
    puppet: bool = False
    label: str | None = None
    favorites: list[int] = field(default_factory=list)
    """Pozițiile concertelor alese, în lista serii."""
    starts: list[datetime] = field(default_factory=list)
    """Orele de început ale favoriților, crescător."""
    arrives_at: datetime | None = None
    leaves_at: datetime | None = None
    first: int = 0
    after: int = 0
    """Fereastra pe intervale: de la sfârșitul intervalului `first` până înaintea lui `after`."""
    counted: bool = False
    """Dacă fereastra lui intră în curbe; vezi `_mark_groups`."""
    stays: list[Visit] = field(default_factory=list)
    stay_starts: list[datetime] = field(default_factory=list)
    sent: list[datetime] = field(default_factory=list)
    eta: list[datetime] = field(default_factory=list)
    distance: list[int] = field(default_factory=list)
    """Distanța fiecărui `approach`, în metri, în aceeași ordine ca `sent`."""
    zones: list[str | None] = field(default_factory=list)
    """Zona de apropiere păstrată a fiecărui `approach`, în aceeași ordine ca `sent`."""

    def state(self, moment: datetime) -> tuple[int, datetime | None]:
        """Starea la un moment dat și, pentru cine e pe drum, ora la care ajunge."""
        left = None
        index = bisect_right(self.stay_starts, moment) - 1
        if index >= 0:
            left = self.stays[index].end
            if left is None or moment < left:
                return INSIDE, None
        index = bisect_right(self.sent, moment) - 1
        if index >= 0 and (left is None or self.sent[index] > left):
            arrival = self.eta[index]
            if arrival + ETA_GRACE < moment:
                return GONE, None
            return ON_THE_WAY, max(arrival, moment)
        return (NOT_DEPARTED if left is None else GONE), None

    def gate(self, moment: datetime, zone_gates: Mapping[str, str]) -> str | None:
        """N2: intrarea spre care vine un telefon pe drum, din ultimul `approach` cu zonă trimis
        după ultima ieșire; `zone_gates` ține doar zonele care duc spre o intrare în complex."""
        left = None
        index = bisect_right(self.stay_starts, moment) - 1
        if index >= 0:
            left = self.stays[index].end
        for index in range(bisect_right(self.sent, moment) - 1, -1, -1):
            if left is not None and self.sent[index] <= left:
                break
            zone = self.zones[index] if index < len(self.zones) else None
            if zone is not None:
                return zone_gates.get(zone)
        return None

    def last_distance(self, moment: datetime) -> int:
        """Distanța ultimului `approach` de până la un moment; doar pentru cine este pe drum."""
        return self.distance[bisect_right(self.sent, moment) - 1]

    def next_arrival(self, moment: datetime) -> datetime | None:
        """Când este așteptat un neplecat: înaintea următorului favorit care nu a început."""
        index = bisect_right(self.starts, moment)
        if index == len(self.starts):
            return None
        return max(self.starts[index] - ARRIVE_BEFORE, moment)


@dataclass(frozen=True)
class Tally:
    """O cifră înainte de scalare: telefoanele pe care se sprijină și câte se numără parțial."""

    devices: int = 0
    partial: int = 0

    @property
    def weight(self) -> Fraction:
        return self.devices - self.partial + self.partial * BASE_ATTENDANCE

    def plus(self, partial: bool = False) -> "Tally":
        return Tally(self.devices + 1, self.partial + partial)

    def __add__(self, other: "Tally") -> "Tally":
        return Tally(self.devices + other.devices, self.partial + other.partial)


class _Series:
    """Cifre pe intervale, adunate ca diferențe: un telefon acoperă un șir de intervale."""

    def __init__(self, size: int) -> None:
        self.devices = [0] * (size + 1)
        self.partial = [0] * (size + 1)

    def cover(self, first: int, after: int, partial: bool = False) -> None:
        after = min(after, len(self.devices) - 1)
        if first < after:
            self.devices[first] += 1
            self.devices[after] -= 1
            if partial:
                self.partial[first] += 1
                self.partial[after] -= 1

    def add(self, index: int, partial: bool = False) -> None:
        self.cover(index, index + 1, partial)

    def tallies(self) -> list[Tally]:
        return [
            Tally(devices, partial)
            for devices, partial in zip(
                accumulate(self.devices[:-1]), accumulate(self.partial[:-1]), strict=True
            )
        ]


@dataclass(frozen=True)
class Card:
    performance: Row
    status: str
    chosen: Tally
    inside: Tally
    on_time: Tally
    late: Tally
    not_departed: Tally
    expected: Tally
    started: bool


@dataclass(frozen=True)
class Ring:
    """Un inel de distanță înainte de scalare: cine este în el și cine ajunge în 15 minute."""

    distance_m: int
    on_the_way: Tally
    arriving: Tally
    hidden: bool = False
    arriving_hidden: bool = False


@dataclass(frozen=True)
class GateTally:
    """O intrare în complex înainte de scalare: cine vine spre ea și cine ajunge în 15 minute."""

    gate_id: str
    on_the_way: Tally
    arriving: Tally


@dataclass(frozen=True)
class Approach:
    """N2–N4, înainte de scalare."""

    gates: list[GateTally]
    """Toate intrările în complex ale evenimentului, în ordinea din hartă, și cele fără zonă."""
    zoned: list[str]
    """Intrările spre care duce cel puțin o zonă: elementele lui `gates` din `/approach-rings`."""
    hidden: bool
    """N4: `on_the_way` ascuns la toate intrările."""
    ring_arriving: int = 0
    """Telefoanele care sosesc în 15 minute, adunate pe toate inelele (N6-e)."""
    ring_arriving_hidden: bool = False
    """Dacă vreun inel are `arriving_15m` ascuns (N6-f)."""
    loose_late: int = 0
    """Telefoanele de pe inele fără intrare care nu sosesc în 15 minute (N6-g)."""


NO_APPROACH = Approach(gates=[], zoned=[], hidden=False)


@dataclass(frozen=True)
class Outlook:
    """Tot ce întorc cele două endpoint-uri, înainte de ascundere și de scalare."""

    event_id: str
    night: Row
    now: datetime
    simulated: bool
    factors: estimates.Factors
    intervals: list[tuple[datetime, datetime]]
    begun: int
    """Câte intervale au început, deci câte au o valoare măsurată."""
    predicted: list[Tally]
    corrected: list[Tally]
    actual: list[Tally]
    actual_hidden: list[bool]
    arrivals_predicted: list[Tally]
    arrivals_corrected: list[Tally]
    arrivals_actual: list[Tally]
    arrivals_actual_hidden: list[bool]
    """Intervalele ale căror sosiri măsurate se ascund; în ele se ascund și cele corectate."""
    arrivals_corrected_hidden: list[bool]
    next_arrivals: list[Tally]
    cards: list[Card]
    artist_ids: frozenset[str]
    """Toți artiștii din programul evenimentului, din orice seară."""
    rings: list[Ring]
    """De la cel mai depărtat la cel mai apropiat."""
    puppets: list[schemas.PuppetApproach]
    approach: Approach = NO_APPROACH


async def _performances(connection: AsyncConnection, event_id: str) -> list[Row]:
    rows = await connection.execute(
        select(
            Performance.id,
            Performance.evening,
            Performance.artist_id,
            Artist.name,
            Performance.stage_zone_id,
            Performance.starts_at,
            Performance.ends_at,
        )
        .join(Artist, Artist.id == Performance.artist_id)
        .where(Performance.event_id == event_id)
        .order_by(Performance.starts_at, Performance.id)
    )
    return list(rows)


async def _guests(
    connection: AsyncConnection,
    snapshot: Snapshot,
    night: Row,
    performances: Sequence[Row],
) -> dict[UUID, Guest]:
    clock, event_id = snapshot.clock, snapshot.event_id
    since = night.starts_at - SIGNALS_FROM
    by_artist: dict[str, list[int]] = {}
    for index, performance in enumerate(performances):
        by_artist.setdefault(performance.artist_id, []).append(index)

    guests: dict[UUID, Guest] = {}
    rows = await connection.execute(
        select(
            Device.id, Device.virtual, Device.puppet, Device.label, Preference.favorite_artist_ids
        )
        .join(Ticket, Ticket.device_id == Device.id)
        .outerjoin(
            Preference, (Preference.device_id == Device.id) & (Preference.event_id == event_id)
        )
        .where(Ticket.event_id == event_id)
    )
    for row in rows:
        if row.id in guests:
            continue
        guest = guests[row.id] = Guest(virtual=row.virtual, puppet=row.puppet, label=row.label)
        chosen = {
            index
            for artist in row.favorite_artist_ids or ()
            for index in by_artist.get(artist, ())
        }
        if chosen:
            guest.favorites = sorted(chosen)
            guest.starts = [performances[index].starts_at for index in guest.favorites]
            guest.arrives_at = guest.starts[0] - ARRIVE_BEFORE
            guest.leaves_at = (
                max(performances[index].ends_at for index in guest.favorites) + STAY_AFTER
            )

    for phone in snapshot.phones:
        guest = guests.get(phone.device_id)
        if guest is None:
            continue
        guest.stays = sorted(
            (
                visit
                for visit in phone.visits
                if visit.zone_id == snapshot.perimeter_id
                and (visit.end is None or visit.end > since)
            ),
            key=lambda visit: visit.start,
        )
        guest.stay_starts = [visit.start for visit in guest.stays]

    signals: dict[UUID, list[tuple[datetime, datetime, int, str | None]]] = {}
    rows = await connection.execute(
        select(
            LocationEvent.device_id,
            LocationEvent.occurred_at,
            LocationEvent.time_basis,
            LocationEvent.distance_m,
            LocationEvent.eta_seconds,
            LocationEvent.approach_zone_id,
        ).where(LocationEvent.type == "approach", until(clock, LocationEvent))
    )
    for row in rows:
        if row.device_id not in guests:
            continue
        sent = clock.to_event(row.occurred_at, row.time_basis)
        seconds = row.eta_seconds
        if seconds is None:
            seconds = (row.distance_m or 0) / FALLBACK_SPEED_MPS
        # Durata este pe ceasul semnalului, deci se adună înainte de trecerea pe ceasul serii.
        arrival = clock.to_event(row.occurred_at + timedelta(seconds=seconds), row.time_basis)
        signals.setdefault(row.device_id, []).append(
            (sent, max(arrival, sent), row.distance_m or 0, row.approach_zone_id)
        )
    for device_id, items in signals.items():
        _place(guests[device_id], items, since, clock.now)
    return guests


def _place(
    guest: Guest,
    items: list[tuple[datetime, datetime, int, str | None]],
    since: datetime,
    now: datetime,
) -> None:
    """Semnalele `approach` ale serii (de la `since` până la `now`), în ordinea momentului:
    `(trimis, sosire, distanță, zonă)`, toate pe ceasul evenimentului."""
    # La aceeași secundă rămâne semnalul cu sosirea cea mai târzie, oricum ar fi sosit.
    items = sorted(
        (item for item in items if since <= item[0] <= now),
        key=lambda item: (item[0], item[1], item[2], item[3] or ""),
    )
    guest.sent = [sent for sent, _, _, _ in items]
    guest.eta = [arrival for _, arrival, _, _ in items]
    guest.distance = [distance for _, _, distance, _ in items]
    guest.zones = [zone for _, _, _, zone in items]


def _mark_groups(guests: list[Guest], ends: list[datetime], starts_at: datetime) -> None:
    """Alege ferestrele care intră în curbe: cele cu cel puțin `MIN_GROUP` ferestre numărate în
    aceeași celulă de sosire și cel puțin atâtea care pleacă în același interval.

    Un grup mai mic ar face în curbă o treaptă cât el, deci s-ar afla din diferența dintre două
    puncte sau dintre curbă și sosiri, deși cardul și sosirile lui sunt ascunse. Treapta curbei de
    la sfârșitul intervalului i ține ferestrele din `(ends[i-1], ends[i]]`, iar sosirile
    intervalului, pe cele din `[starts_i, ends_i)`: o fereastră care începe exact la o margine
    este în treapta unui interval și în sosirile următorului. De aceea celula este fie interiorul
    unui interval, `(ends[i-1], ends[i])`, fie un singur moment de margine (`starts_at` sau
    sfârșitul unui interval): o treaptă este un interior plus marginea care îl închide, sosirile
    unui interval sunt marginea care îl deschide plus interiorul, deci orice diferență dintre ele
    este făcută din celule de 0 sau de cel puțin `MIN_GROUP` ferestre. Ferestrele care încep
    înaintea serii nu intră în sosiri și sunt celule ale lor: cele care mai sunt la primul punct
    al curbei (prezența de acolo minus sosirile primului interval) și cele plecate până atunci,
    care nu apar nicăieri. La fel cele care încep după `ends_at`. Scoaterea unui grup poate
    micșora altul, deci se repetă până nu mai iese nimeni.
    """
    alive = [guest for guest in guests if guest.leaves_at is not None]
    edges = {starts_at, *ends}
    for guest in alive:
        guest.first = bisect_left(ends, guest.arrives_at)
        guest.after = bisect_left(ends, guest.leaves_at)

    def cell(guest: Guest) -> tuple[str, object]:
        """Celula de sosire a ferestrei."""
        if guest.arrives_at < starts_at:
            # Cele care mai sunt la primul punct al curbei, separat de cele plecate până atunci.
            return "before", guest.after > 0
        if guest.arrives_at in edges:
            return "edge", guest.arrives_at
        # Interiorul intervalului; `len(ends)` pentru ce începe după seară.
        return "inside", guest.first

    while True:
        arriving = Counter(cell(guest) for guest in alive)
        leaving = Counter(guest.after for guest in alive)
        kept = [
            guest
            for guest in alive
            if arriving[cell(guest)] >= estimates.MIN_GROUP
            and leaving[guest.after] >= estimates.MIN_GROUP
        ]
        if len(kept) == len(alive):
            break
        alive = kept
    for guest in alive:
        guest.counted = True


def _stays(leaves_at: datetime | None, since: datetime) -> bool:
    """Dacă cel aflat înăuntru de la `since` mai are din fereastră; altfel nu se știe cât rămâne."""
    return leaves_at is not None and since < leaves_at


def _intervals(night: Row) -> list[tuple[datetime, datetime]]:
    intervals = []
    starts_at = night.starts_at
    while starts_at < night.ends_at:
        ends_at = min(starts_at + INTERVAL, night.ends_at)
        intervals.append((starts_at, ends_at))
        starts_at = ends_at
    return intervals


def _present(stays: list[tuple[datetime, datetime | None]], moments: list[datetime]) -> list[int]:
    """Câte intervale `[start, end)` cuprind fiecare moment."""
    starts = sorted(start for start, _ in stays)
    ends = sorted(end for _, end in stays if end is not None)
    return [bisect_right(starts, moment) - bisect_right(ends, moment) for moment in moments]


def _card(performance: Row, index: int, guests: list[Guest], now: datetime) -> Card:
    """Starea celor care au ales concertul, acum sau, dacă a început, la ora de start."""
    start = performance.starts_at
    started = now >= start
    moment = start if started else now
    chosen = inside = on_time = late = not_departed = Tally()
    for guest in guests:
        if index not in guest.favorites:
            continue
        chosen = chosen.plus()
        state, arrival = guest.state(moment)
        if state == INSIDE:
            inside = inside.plus()
        elif state == ON_THE_WAY:
            if arrival <= start:
                on_time = on_time.plus()
            else:
                late = late.plus()
        elif state == NOT_DEPARTED:
            not_departed = not_departed.plus()
    expected = inside + on_time + Tally(not_departed.devices, not_departed.devices)
    if now < start:
        status = "upcoming"
    else:
        status = "live" if now < performance.ends_at else "ended"
    return Card(performance, status, chosen, inside, on_time, late, not_departed, expected, started)


def _with_complement(counts: Sequence[int], hidden: list[bool]) -> list[bool]:
    """Ascunde și a doua cifră când una singură este ascunsă, ca să nu iasă din total.

    Totalul cifrelor se vede în sosiri și în prognoză, deci o singură cifră ascunsă ar fi
    totalul minus cele vizibile. Se ascunde cea mai mică cifră vizibilă diferită de zero; la
    egalitate, prima. Fără niciuna, totalul este chiar cifra ascunsă și se ascunde și acolo.
    """
    if sum(hidden) == 1:
        visible = [index for index, number in enumerate(counts) if number and not hidden[index]]
        if visible:
            hidden[min(visible, key=lambda index: counts[index])] = True
    return hidden


def _gates_hidden(rings: Sequence[Ring], loose: Sequence[int], gates: Sequence[int]) -> bool:
    """N4: dacă `on_the_way` se ascunde la toate intrările.

    `loose` sunt telefoanele fără intrare de pe fiecare inel, în ordinea inelelor; `gates`,
    telefoanele fiecărei intrări."""
    return (
        any(estimates.is_hidden(number) for number in gates)
        or estimates.is_hidden(sum(loose))
        or any(estimates.is_hidden(number) for number in loose)
        or (any(ring.hidden for ring in rings) and sum(gates) > 0)
    )


def _rings(
    guests: dict[UUID, Guest],
    thresholds: Sequence[int],
    now: datetime,
    evening_over: bool,
    entrances: Sequence[str] = (),
    zone_gates: Mapping[str, str] | None = None,
) -> tuple[list[Ring], list[schemas.PuppetApproach], Approach]:
    """Telefoanele de pe drum, pe inele, și marionetele dintre ele; apoi, pe aceleași telefoane,
    intrările spre care vin (N2–N4).

    „Pe drum” este starea din `Guest.state`, aceeași ca pe carduri și în sosiri. `entrances`
    sunt intrările în complex, în ordinea din hartă; `zone_gates`, zonele care duc spre ele.
    """
    zone_gates = zone_gates or {}
    nearest_first = sorted(set(thresholds))
    on_the_way = dict.fromkeys(nearest_first, Tally())
    arriving = dict.fromkeys(nearest_first, Tally())
    loose = dict.fromkeys(nearest_first, 0)
    loose_late = 0
    gate_on = dict.fromkeys(entrances, Tally())
    gate_arriving = dict.fromkeys(entrances, Tally())
    puppets = []
    for device_id, guest in guests.items():
        if evening_over:
            break
        state, arrival = guest.state(now)
        if state != ON_THE_WAY:
            continue
        index = bisect_left(nearest_first, guest.last_distance(now))
        if index == len(nearest_first):
            continue
        ring = nearest_first[index]
        on_the_way[ring] = on_the_way[ring].plus()
        soon = arrival < now + RING_AHEAD
        if soon:
            arriving[ring] = arriving[ring].plus()
        gate = guest.gate(now, zone_gates)
        if gate in gate_on:
            gate_on[gate] = gate_on[gate].plus()
            if soon:
                gate_arriving[gate] = gate_arriving[gate].plus()
        else:
            loose[ring] += 1
            loose_late += not soon
        if guest.puppet:
            puppets.append(
                schemas.PuppetApproach(
                    device_id=device_id,
                    label=guest.label or "iPhone",
                    distance_m=ring,
                    eta_seconds=int((arrival - now).total_seconds()),
                )
            )
    puppets.sort(key=lambda puppet: (puppet.label, str(puppet.device_id)))
    order = list(reversed(nearest_first))
    inside = [on_the_way[ring].devices for ring in order]
    soon = [arriving[ring].devices for ring in order]
    hidden = _with_complement(inside, [estimates.is_hidden(number) for number in inside])
    soon_hidden = _with_complement(
        soon,
        [
            estimates.is_hidden(number)
            # Restul inelului s-ar afla scăzând din `on_the_way`.
            or estimates.is_hidden(total - number)
            # Un `on_the_way` ascuns s-ar vedea din cei care sosesc.
            or (covered and number > 0)
            for number, total, covered in zip(soon, inside, hidden, strict=True)
        ],
    )
    rings = [
        Ring(ring, on_the_way[ring], arriving[ring], hidden[index], soon_hidden[index])
        for index, ring in enumerate(order)
    ]
    zoned = set(zone_gates.values())
    approach = Approach(
        gates=[GateTally(gate, gate_on[gate], gate_arriving[gate]) for gate in entrances],
        zoned=[gate for gate in entrances if gate in zoned],
        hidden=_gates_hidden(
            rings,
            [loose[ring] for ring in order],
            [gate_on[gate].devices for gate in entrances if gate in zoned],
        ),
        ring_arriving=sum(soon),
        ring_arriving_hidden=any(soon_hidden),
        loose_late=loose_late,
    )
    return rings, puppets, approach


def _outlook(
    snapshot: Snapshot,
    night: Row,
    performances: list[Row],
    guests: dict[UUID, Guest],
    factors: estimates.Factors,
    thresholds: Sequence[int] = (),
    entrances: Sequence[str] = (),
) -> Outlook:
    now = snapshot.clock.now
    tonight = [row for row in performances if row.evening == night.evening]
    intervals = _intervals(night)
    size = len(intervals)
    starts = [start for start, _ in intervals]
    ends = [end for _, end in intervals]
    # Intervalele încheiate au prognoza de la începutul lor; restul, pe cea de acum.
    over = bisect_right(ends, now)
    begun = bisect_right(starts, now)
    everyone = list(guests.values())

    def slot(moment: datetime) -> int:
        """Intervalul `[starts_at, ends_at)` al unei sosiri. Ce cade înaintea serii sau de la
        sfârșitul ei încolo nu ține de niciun interval: întoarce `size`."""
        if not night.starts_at <= moment < night.ends_at:
            return size
        return bisect_right(ends, moment)

    predicted, arrivals_predicted = _Series(size), _Series(size)
    corrected, arrivals_corrected = _Series(size), _Series(size)
    arrivals_actual = _Series(size)
    next_arrivals = [Tally()] * len(NEXT)
    evening_over = now >= night.ends_at
    # Intervalul în curs (`size` în afara serii) și câți sunt așteptați în el fără să fi intrat.
    current, waiting = slot(now), 0
    # Înaintea serii: grupurile prin care primul punct al curbei corectate diferă de sosirile
    # corectate ale primului interval. Cei dinăuntru numărați la primul punct, cei așteptați
    # numărați acolo fără să sosească în interval și cei care sosesc în el fără să fie numărați.
    staying = only_present = only_arriving = 0

    _mark_groups(everyone, ends, night.starts_at)
    zone_gates = {
        zone: gate for zone, gate in content.map_approach_zones() if gate in set(entrances)
    }
    rings, puppets, approach = _rings(
        guests, thresholds, now, evening_over, entrances, zone_gates
    )

    for guest in everyone:
        leaves_at = guest.leaves_at
        if guest.counted:
            predicted.cover(guest.first, guest.after, True)
            if (index := slot(guest.arrives_at)) < size:
                arrivals_predicted.add(index, True)

        def after(since: datetime, leaves_at: datetime | None = leaves_at) -> int:
            """Primul interval la al cărui sfârșit nu mai este numărat cel sosit la `since`."""
            until = leaves_at if _stays(leaves_at, since) else since + LINGER
            return bisect_left(ends, until)

        # Intrările măsurate, o dată pe interval. O intrare dinaintea serii nu este sosirea
        # niciunui interval, deși telefonul este înăuntru; o reintrare din seară este.
        entered = {
            slot(stay.start)
            for stay in guest.stays
            if stay.start <= now and night.starts_at <= stay.start < night.ends_at
        }
        # Corectatul ține aceleași telefoane ca măsuratul, plus pe cei încă așteptați.
        for index in entered:
            arrivals_actual.add(index)
            arrivals_corrected.add(index)

        # Prognoza de acum, pentru intervalul în curs și pentru cele viitoare.
        state, arrival = guest.state(now)
        partial = state == NOT_DEPARTED
        if partial:
            arrival = guest.next_arrival(now) if guest.counted else None
        if state == INSIDE:
            corrected.cover(over, after(now))
            staying += not begun and after(now) > 0
        elif arrival is not None and not evening_over:
            step = max(bisect_left(ends, arrival), over)
            corrected.cover(step, after(arrival), partial)
            # Cel așteptat înaintea serii nu a intrat încă: sosește, cel mai devreme, la `starts_at`.
            if (index := slot(max(arrival, night.starts_at))) < size and index not in entered:
                arrivals_corrected.add(index, partial)
                if index == current:
                    waiting += 1
            if not begun:
                present = step == 0 < after(arrival)
                only_present += present and index != 0
                only_arriving += index == 0 and not present
            for position, ahead in enumerate(NEXT):
                if arrival < now + ahead:
                    next_arrivals[position] = next_arrivals[position].plus(partial)

        # Intervalele încheiate: ce se credea la sfârșitul fiecăruia.
        for index in range(over):
            end = ends[index]
            state, arrival = guest.state(end)
            if state == INSIDE:
                corrected.add(index)
            elif state == ON_THE_WAY:
                # Ajuns la poartă, cu ETA trecut de cel mult `ETA_GRACE`.
                if arrival <= end:
                    corrected.add(index)
            elif state == NOT_DEPARTED and guest.counted:
                arrival = guest.next_arrival(end)
                if arrival is not None and arrival <= end < leaves_at:
                    corrected.add(index, True)

    # Curba măsurată: telefoanele cu bilet din perimetru, la sfârșitul intervalului sau acum.
    moments = [min(end, now) for end in ends[:begun]]
    stays = {
        audience: [
            (visit.start, visit.end)
            for phone in snapshot.phones
            if phone.audience == audience
            for visit in phone.visits
            if visit.zone_id == snapshot.perimeter_id
        ]
        for audience in ("ticket", "promenade")
    }
    inside = {audience: _present(stays[audience], moments) for audience in stays}
    # Cei intrați înaintea serii și aflați înăuntru la primul punct al curbei măsurate: prezența
    # de acolo minus sosirile primului interval. Un grup de 1–9 ascunde sosirile primului interval.
    first_point = min(ends[0], now) if ends else now
    early = sum(
        1
        for start, end in stays["ticket"]
        if start < night.starts_at and (end is None or end > first_point)
    )
    actual_hidden = [
        estimates.is_hidden(tally.devices) or (index == 0 and estimates.is_hidden(early))
        for index, tally in enumerate(arrivals_actual.tallies())
    ]
    # Corectatul minus măsuratul sunt cei așteptați: în intervalul în curs, 1–9 îl ascund.
    corrected_hidden = [
        hidden or (index == current and estimates.is_hidden(waiting))
        for index, hidden in enumerate(actual_hidden)
    ]
    # Înaintea serii, primul punct al curbei corectate minus sosirile corectate ale primului
    # interval este făcut din cele trei grupuri: unul de 1–9 ascunde sosirile.
    if corrected_hidden and any(map(estimates.is_hidden, (staying, only_present, only_arriving))):
        corrected_hidden[0] = True
    return Outlook(
        event_id=snapshot.event_id,
        night=night,
        now=now,
        simulated=figures._simulated(snapshot.clock, snapshot.phones)
        or any(guest.virtual for guest in everyone),
        factors=factors,
        intervals=intervals,
        begun=begun,
        predicted=predicted.tallies(),
        corrected=corrected.tallies(),
        actual=[Tally(number) for number in inside["ticket"]],
        actual_hidden=[estimates.is_hidden(number) for number in inside["promenade"]],
        arrivals_predicted=arrivals_predicted.tallies(),
        arrivals_corrected=arrivals_corrected.tallies(),
        arrivals_actual=arrivals_actual.tallies(),
        arrivals_actual_hidden=actual_hidden,
        arrivals_corrected_hidden=corrected_hidden,
        next_arrivals=next_arrivals,
        cards=[
            _card(performance, index, everyone, now)
            for index, performance in enumerate(tonight)
        ],
        artist_ids=frozenset(row.artist_id for row in performances),
        rings=rings,
        puppets=puppets,
        approach=approach,
    )


def _entrances(snapshot: Snapshot) -> list[str]:
    """Intrările în complex ale evenimentului (perimetrul, fără intrarea personalului, ca în
    `gate_staffing`), în ordinea porților din hartă."""
    found = {
        gate.sensor.gate_id
        for gate in snapshot.gates
        if gate.access != "staff" and gate.sensor.zone_id == snapshot.perimeter_id
    }
    return [gate_id for gate_id, _ in content.map_gates() if gate_id in found]


async def _load(engine: AsyncEngine, event_id: str, evening: date | None) -> Outlook:
    async with engine.connect() as connection:
        snapshot = await figures.load_snapshot(connection, event_id)
        night = await figures._evening(connection, event_id, evening, snapshot.clock.now)
        performances = await _performances(connection, event_id)
        tonight = [row for row in performances if row.evening == night.evening]
        guests = await _guests(connection, snapshot, night, tonight)
        thresholds = await connection.scalar(
            select(Event.approach_thresholds_m).where(Event.id == event_id)
        )
    return _outlook(
        snapshot,
        night,
        performances,
        guests,
        _factors(snapshot, night),
        thresholds or (),
        _entrances(snapshot),
    )


class _Shared:
    """Ține un calcul cel mult `SHARED_SECONDS`, pentru cererile care vin deodată."""

    def __init__(self) -> None:
        self.locks: dict[tuple, asyncio.Lock] = {}
        self.kept: dict[tuple, tuple[float, Outlook]] = {}

    async def outlook(self, engine: AsyncEngine, event_id: str, evening: date | None) -> Outlook:
        key = (id(engine), id(asyncio.get_running_loop()), event_id, evening)
        async with self.locks.setdefault(key, asyncio.Lock()):
            taken_at, outlook = self.kept.get(key, (0.0, None))
            if outlook is None or time.monotonic() - taken_at >= SHARED_SECONDS:
                outlook = await _load(engine, event_id, evening)
                self.kept[key] = (time.monotonic(), outlook)
            return outlook


_shared = _Shared()


def _estimate(tally: Tally, factors: estimates.Factors, hidden: bool = False) -> schemas.Estimate:
    if hidden or estimates.is_hidden(tally.devices):
        return schemas.Estimate(hidden=True)
    return schemas.Estimate(
        hidden=False,
        people=estimates.rounded(float(tally.weight) * factors["ticket"]),
        devices=tally.devices,
    )


def _points(
    outlook: Outlook,
    predicted: list[Tally],
    corrected: list[Tally],
    actual: list[Tally],
    hidden: list[bool] | None = None,
    corrected_hidden: list[bool] | None = None,
) -> list[schemas.CurvePoint]:
    factors = outlook.factors
    return [
        schemas.CurvePoint.of(
            starts_at=starts_at,
            ends_at=ends_at,
            predicted=_estimate(predicted[index], factors),
            corrected=_estimate(
                corrected[index], factors, bool(corrected_hidden and corrected_hidden[index])
            ),
            actual=(
                _estimate(actual[index], factors, bool(hidden and hidden[index]))
                if index < outlook.begun
                else None
            ),
        )
        for index, (starts_at, ends_at) in enumerate(outlook.intervals)
    ]


def _peak(outlook: Outlook, tallies: list[Tally], hidden: list[bool] | None = None):
    """Primul interval cu valoarea cea mai mare; `None` dacă curba nu are niciun punct."""
    if not tallies:
        return None
    index = max(range(len(tallies)), key=lambda index: (tallies[index].weight, -index))
    starts_at, ends_at = outlook.intervals[index]
    return schemas.PeakInterval(
        starts_at=starts_at,
        ends_at=ends_at,
        people=_estimate(tallies[index], outlook.factors, bool(hidden and hidden[index])),
    )


async def get_forecast(
    engine: AsyncEngine, event_id: str, evening: date | None = None, artist_id: str | None = None
) -> schemas.Forecast:
    outlook = await _shared.outlook(engine, event_id, evening)
    if artist_id is not None and artist_id not in outlook.artist_ids:
        raise not_found("Artistul")
    factors = outlook.factors
    measured = outlook.actual[: outlook.begun]
    return schemas.Forecast(
        event_id=event_id,
        evening=outlook.night.evening,
        as_of=outlook.now,
        simulated=outlook.simulated,
        interval_minutes=int(INTERVAL.total_seconds()) // 60,
        curve=_points(
            outlook, outlook.predicted, outlook.corrected, outlook.actual, outlook.actual_hidden
        ),
        peak=schemas.ForecastPeaks.of(
            predicted=_peak(outlook, outlook.predicted),
            corrected=_peak(outlook, outlook.corrected),
            actual=_peak(outlook, measured, outlook.actual_hidden),
        ),
        artists=[
            schemas.ArtistCard.of(
                performance_id=card.performance.id,
                artist=schemas.Artist(
                    artist_id=card.performance.artist_id, name=card.performance.name
                ),
                stage_zone_id=card.performance.stage_zone_id,
                starts_at=card.performance.starts_at,
                ends_at=card.performance.ends_at,
                status=card.status,
                chosen=_estimate(card.chosen, factors),
                inside=_estimate(card.inside, factors),
                on_time=_estimate(card.on_time, factors),
                late=_estimate(card.late, factors),
                not_departed=_estimate(card.not_departed, factors),
                expected_at_start=_estimate(card.expected, factors),
                actual_at_start=_estimate(card.inside, factors) if card.started else None,
            )
            for card in outlook.cards
            if artist_id in (None, card.performance.artist_id)
        ],
    )


async def get_arrivals(
    engine: AsyncEngine, event_id: str, evening: date | None = None
) -> schemas.Arrivals:
    return _arrivals(event_id, await _shared.outlook(engine, event_id, evening))


def _arrivals(event_id: str, outlook: Outlook) -> schemas.Arrivals:
    next_15m, next_30m, next_60m = (
        _estimate(tally, outlook.factors) for tally in outlook.next_arrivals
    )
    return schemas.Arrivals(
        event_id=event_id,
        evening=outlook.night.evening,
        as_of=outlook.now,
        simulated=outlook.simulated,
        interval_minutes=int(INTERVAL.total_seconds()) // 60,
        next_15m=next_15m,
        next_30m=next_30m,
        next_60m=next_60m,
        intervals=_points(
            outlook,
            outlook.arrivals_predicted,
            outlook.arrivals_corrected,
            outlook.arrivals_actual,
            outlook.arrivals_actual_hidden,
            outlook.arrivals_corrected_hidden,
        ),
    )


def approach_zones_on() -> bool:
    """Cifrele pe intrări apar doar cu `APPROACH_ZONES_ENABLED` și cu zone de apropiere în hartă."""
    return config.APPROACH_ZONES_ENABLED and bool(content.map_approach_zones())


def _approach_gates(outlook: Outlook) -> list[schemas.ApproachGate] | None:
    """N3–N4: `gates` din `/approach-rings`, sau `None` când nu apare."""
    if not approach_zones_on():
        return None
    names = dict(content.map_gates())
    approach = outlook.approach
    return [
        schemas.ApproachGate.of(
            gate_id=gate.gate_id,
            name=names.get(gate.gate_id),
            on_the_way=_estimate(gate.on_the_way, outlook.factors, approach.hidden),
        )
        for gate in approach.gates
        if gate.gate_id in approach.zoned
    ]


@dataclass(frozen=True)
class GateApproach:
    """Ce citește `gate_staffing` (N5–N6) despre intrări, înainte de scalare."""

    gates: list[GateTally]
    shown: bool
    """Dacă `gates[].on_the_way` se vede pe `/approach-rings` (N4)."""
    factors: estimates.Factors
    ring_arriving: int = 0
    """Suma `arriving_15m` de pe inele, în telefoane (N6-e)."""
    ring_arriving_hidden: bool = False
    """Dacă vreun inel are `arriving_15m` ascuns (N6-f)."""
    loose_late: int = 0
    """Telefoanele de pe inele fără intrare care nu sosesc în 15 minute (N6-g)."""


async def get_arrivals_and_gates(
    engine: AsyncEngine, event_id: str
) -> tuple[schemas.Arrivals, GateApproach]:
    """Sosirile serii în curs și intrările ei (N5–N6) din ACELAȘI calcul, ca `next_15m` și
    cifrele pe intrări să fie de la același moment. Doar cu zonele de apropiere pornite."""
    outlook = await _shared.outlook(engine, event_id, None)
    approach = outlook.approach
    return _arrivals(event_id, outlook), GateApproach(
        gates=approach.gates,
        shown=not approach.hidden,
        factors=outlook.factors,
        ring_arriving=approach.ring_arriving,
        ring_arriving_hidden=approach.ring_arriving_hidden,
        loose_late=approach.loose_late,
    )


async def get_approach_rings(
    engine: AsyncEngine, event_id: str, evening: date | None = None
) -> schemas.ApproachRings:
    outlook = await _shared.outlook(engine, event_id, evening)
    return schemas.ApproachRings.of(
        event_id=event_id,
        evening=outlook.night.evening,
        as_of=outlook.now,
        simulated=outlook.simulated,
        rings=[
            schemas.ApproachRing(
                distance_m=ring.distance_m,
                on_the_way=_estimate(ring.on_the_way, outlook.factors, ring.hidden),
                arriving_15m=_estimate(ring.arriving, outlook.factors, ring.arriving_hidden),
            )
            for ring in outlook.rings
        ],
        gates=_approach_gates(outlook),
        puppets=outlook.puppets,
    )
