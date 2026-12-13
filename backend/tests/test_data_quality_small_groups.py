"""`GET /v1/events/{event_id}/data-quality`: niciun grup sub 10 prin scădere și niciun moment din
viitorul ceasului.

Orele sunt cele locale ale serii de 12 iulie 2025, ca în `test_figures.py`; ceasul stă la 23:00,
în afară de testele cu ceasul mutat înapoi.
"""

from datetime import UTC, datetime, timedelta
from itertools import combinations

import pytest

from festflow import config
from festflow.services import clock, estimates
from tests.test_data_quality import NOBODY, ROUTE, visible
from tests.test_figures import HIDDEN, PATH, PERIMETER, Night, at, enter, seen, stamp
from tests.test_mcp import TOKEN, serve, with_client
from tests.test_sensors import ARENA, EST, VEST, counted, send


@pytest.fixture
def night(api, monkeypatch):
    night = Night(api, monkeypatch)
    night.now("23:00")
    return night


def factors(data):
    return {scale["audience"]: scale for scale in data["scaling"]}


def numbers(data):
    """Cifrele de telefoane și de intrări pe care le arată răspunsul, inclusiv intrările care ies
    din reper și factor."""
    shown = [data["sample"][name].get("value") for name in ("active_devices", "devices_inside")]
    for scale in data["scaling"]:
        shown.append(scale["sample_entries"].get("value"))
        if "reference_count" in scale:
            shown.append(estimates.rounded(scale["reference_count"] / scale["factor"]))
    return [number for number in shown if number is not None]


def assert_nothing_recoverable(data, hidden_sizes):
    """Nicio cifră arătată și nicio diferență dintre două cifre arătate nu este mărimea unui
    public pe care ocuparea îl ascunde în același moment."""
    shown = numbers(data)
    for number in shown:
        assert number not in hidden_sizes, (number, data)
    for first, second in combinations(shown, 2):
        assert abs(first - second) not in hidden_sizes, (first, second, data)


# --- #325: un grup sub 10 nu se află prin scădere ---


def test_five_ticket_phones_are_not_recoverable(night):
    # 5 telefoane cu bilet (grup sub 10, ascuns în ocupare) și 20 fără bilet, toți înăuntru.
    # Nicio citire de la porți: seara arată ca la începutul demo-ului.
    night.phones(5, enter(PERIMETER, "22:00"), seen("22:58"), ticket=True)
    night.phones(20, enter(PERIMETER, "22:00"), seen("22:58"))
    inside = night.get(f"{PATH}/occupancy")["inside"]
    assert (inside["ticket"], inside["promenade"]) == (HIDDEN, HIDDEN)
    data = night.get(ROUTE)
    assert_nothing_recoverable(data, {5})
    assert data["sample"] == {"active_devices": HIDDEN, "devices_inside": visible(25)}
    # Altfel 25 − 20 = 5 ar fi grupul cu bilet.
    assert data["scaling"] == [
        {"audience": "ticket", "factor": 1.0, "basis": "none", "sample_entries": HIDDEN},
        {"audience": "promenade", "factor": 1.0, "basis": "none", "sample_entries": HIDDEN},
    ]


def test_the_mcp_tool_shows_the_same_hidden_samples(night, monkeypatch):
    night.phones(5, enter(PERIMETER, "22:00"), seen("22:58"), ticket=True)
    night.phones(20, enter(PERIMETER, "22:00"), seen("22:58"))
    monkeypatch.setattr(config, "MCP_TOKEN", TOKEN)
    with serve() as url:
        result = with_client(url, lambda client: client.call_tool("get_data_quality", {}))
    assert not result.is_error, result.content
    assert result.structured_content == night.get(ROUTE)
    scales = result.structured_content["scaling"]
    assert [scale["sample_entries"] for scale in scales] == [HIDDEN, HIDDEN]


GATES = ["none", "complex", "ticketed", "both"]


def count_gates(night, gates):
    """Citirile porților: 150 + 100 / 2 = 200 de intrări în complex, 100 la Poarta Arenei."""
    readings = []
    if gates in ("complex", "both"):
        readings += [counted(VEST, 150, "22:05"), counted(EST, 100, "22:05", "unknown")]
    if gates in ("ticketed", "both"):
        readings.append(counted(ARENA, 100, "22:15"))
    if readings:
        send(night.api, *readings)


@pytest.mark.parametrize("size", [0, 1, 5, 9, 10])
@pytest.mark.parametrize("gates", GATES)
@pytest.mark.parametrize("path", ["arena", "perimeter"])
@pytest.mark.parametrize("small", ["ticket", "promenade"])
def test_a_small_audience_is_not_recoverable(night, small, path, gates, size):
    # Publicul mic are `size` telefoane, celălalt 10; toți sunt înăuntru și au semnalat la 22:58,
    # deci activi. Cei cu bilet intră și în Arenă, dacă `path` o cere.
    ticket, promenade = (size, 10) if small == "ticket" else (10, size)
    arena = [enter("arena", "22:10")] if path == "arena" else []
    night.phones(ticket, enter(PERIMETER, "22:00"), *arena, seen("22:58"), ticket=True)
    night.phones(promenade, enter(PERIMETER, "22:00"), seen("22:58"))
    count_gates(night, gates)
    hidden_sizes = {size} if estimates.is_hidden(size) else set()
    inside = night.get(f"{PATH}/occupancy")["inside"]
    assert (inside["ticket"] == HIDDEN) == bool(hidden_sizes)
    data = night.get(ROUTE)
    assert_nothing_recoverable(data, hidden_sizes)
    # Cât ocuparea ascunde publicurile, telefoanele active se ascund odată cu ele.
    everyone = visible(ticket + promenade)
    active = HIDDEN if hidden_sizes else everyone
    assert data["sample"] == {"active_devices": active, "devices_inside": everyone}

    # Ce se arată: cu porțile complexului numărate și fără factor `ticket`, cele două publicuri
    # au același eșantion, al tuturor telefoanelor intrate (`ticket + promenade`, peste prag).
    # Altfel, eșantioanele se ascund împreună când un public are 1–9 telefoane.
    in_arena = ticket if path == "arena" else 0
    shared = gates in ("complex", "both") and not (gates == "both" and in_arena >= 10)
    scales = factors(data)
    if shared:
        expected = {"ticket": ticket + promenade, "promenade": ticket + promenade}
    elif hidden_sizes:
        expected = {"ticket": None, "promenade": None}
    else:
        expected = {"ticket": in_arena, "promenade": promenade}
    for audience, value in expected.items():
        sample = HIDDEN if value is None else visible(value)
        assert scales[audience]["sample_entries"] == sample, scales
        if value is None:
            assert "reference_count" not in scales[audience]


@pytest.mark.parametrize("size", [0, 1, 5, 9, 10])
@pytest.mark.parametrize("small", ["ticket", "promenade"])
def test_a_silent_small_audience_is_not_recoverable(night, small, size):
    # Publicul mic este înăuntru de 20 de minute fără alt semnal, deci nu este activ; celălalt,
    # de 10 telefoane, a semnalat la 22:58. Altfel `devices_inside − active_devices` ar fi el.
    night.phones(size, enter(PERIMETER, "22:40"), ticket=small == "ticket")
    night.phones(10, enter(PERIMETER, "22:00"), seen("22:58"), ticket=small != "ticket")
    hidden_sizes = {size} if estimates.is_hidden(size) else set()
    data = night.get(ROUTE)
    assert_nothing_recoverable(data, hidden_sizes)
    assert data["sample"] == {
        "active_devices": HIDDEN if hidden_sizes else visible(10),
        "devices_inside": visible(size + 10),
    }


def test_a_hidden_sample_takes_the_reference_with_it(night):
    # 20 cu bilet în Arenă (factor 100 / 20 = 5) și 5 pe promenadă. Din reper și factor ar ieși
    # cele 20 de intrări cu bilet, iar 25 − 20 = 5.
    night.phones(20, enter(PERIMETER, "22:00"), enter("arena", "22:10"), seen("22:58"), ticket=True)
    night.phones(5, enter(PERIMETER, "22:00"), seen("22:58"))
    count_gates(night, "both")
    data = night.get(ROUTE)
    assert_nothing_recoverable(data, {5})
    # Factorul rămâne cel de până acum; doar eșantionul și reperul nu se mai văd.
    assert data["scaling"] == [
        {"audience": "ticket", "factor": 5.0, "basis": "sensors", "sample_entries": HIDDEN},
        {"audience": "promenade", "factor": 1.0, "basis": "none", "sample_entries": HIDDEN},
    ]
    inside = night.get(f"{PATH}/occupancy")["inside"]
    assert inside["total"] == {"hidden": False, "people": 125, "devices": 25}


def test_two_large_audiences_show_everything(night):
    night.phones(20, enter(PERIMETER, "22:00"), enter("arena", "22:10"), seen("22:58"), ticket=True)
    night.phones(10, enter(PERIMETER, "22:00"), seen("22:58"))
    count_gates(night, "both")
    # 100 / 20 = 5 cu bilet; (200 − 20 × 5) / 10 = 10 pe promenadă.
    assert night.get(ROUTE)["scaling"] == [
        {
            "audience": "ticket", "factor": 5.0, "basis": "sensors", "reference_count": 100,
            "sample_entries": visible(20),
        },
        {
            "audience": "promenade", "factor": 10.0, "basis": "sensors", "reference_count": 100,
            "sample_entries": visible(10),
        },
    ]  # fmt: skip


# --- #326: un moment din viitorul ceasului nu se numără ---


def use(monkeypatch, wall_now, *anchors):
    """Ceasul cu ancorele date, citit la `wall_now`."""
    simulated = clock.Clock(
        now=anchors[-1].at(wall_now).replace(microsecond=0), wall_now=wall_now, simulated=True,
        anchors=anchors,
    )  # fmt: skip

    async def current(_):
        return simulated

    monkeypatch.setattr(clock, "current", current)
    return simulated


def running(wall, local):
    return clock.Anchor(wall=wall, event=at(local), speed=1, running=True)


def paused(wall, local):
    return clock.Anchor(wall=wall, event=at(local), speed=1, running=False)


def wall(moment, event):
    """Același eveniment, trimis de un telefon real cu ora reală `moment`."""
    return {**event, "occurred_at": moment.strftime("%Y-%m-%dT%H:%M:%SZ"), "time_basis": "wall"}


@pytest.fixture
def wall_now():
    return datetime.now(UTC).replace(microsecond=0)


def moved_back(monkeypatch, wall_now):
    """De la 20:00 două ore reale, apoi înapoi la 19:00 acum un minut real: acum este 19:01."""
    return use(
        monkeypatch, wall_now,
        running(wall_now - timedelta(hours=2), "20:00"),
        running(wall_now - timedelta(minutes=1), "19:00"),
    )  # fmt: skip


def freshness(data):
    active = data["sample"]["active_devices"]
    return data.get("last_event_at"), data.get("freshness_seconds"), active


def test_wall_event_from_before_a_move_back_is_not_fresh_now(night, monkeypatch, wall_now):
    simulated = moved_back(monkeypatch, wall_now)
    assert simulated.now == at("19:01")
    # Acum 5 minute reale, înainte de mutare, ceasul evenimentului arăta 21:55: viitorul de acum.
    sent = wall_now - timedelta(minutes=5)
    assert simulated.to_event(sent, "wall") == at("21:55")
    night.phones(10, enter(PERIMETER, "18:30"), wall(sent, seen("18:31")), virtual=False)
    # Ultimul moment care nu este în viitor este intrarea de la 18:30: acum 31 de minute.
    assert freshness(night.get(ROUTE)) == (stamp("18:30"), 31 * 60, NOBODY)


@pytest.mark.parametrize(("ahead", "counts"), [("19:01:01", True), ("19:01:02", False)])
def test_one_second_after_now_is_still_now(night, monkeypatch, wall_now, ahead, counts):
    # Ceasul a stat la `ahead` o oră reală, apoi a pornit de la 19:00 acum un minut: acum 19:01.
    simulated = use(
        monkeypatch, wall_now,
        paused(wall_now - timedelta(hours=1), ahead),
        running(wall_now - timedelta(minutes=1), "19:00"),
    )  # fmt: skip
    sent = wall_now - timedelta(minutes=30)
    assert simulated.to_event(sent, "wall") == at(ahead)
    night.phones(10, enter(PERIMETER, "18:30"), wall(sent, seen("18:31")), virtual=False)
    expected = (stamp("19:01"), 0, visible(10)) if counts else (stamp("18:30"), 31 * 60, NOBODY)
    assert freshness(night.get(ROUTE)) == expected


def test_an_earlier_wall_moment_still_counts(night, monkeypatch, wall_now):
    # 18:30 timp de o oră reală, salt la 20:00, înapoi la 19:00 acum un minut: acum este 19:01.
    simulated = use(
        monkeypatch, wall_now,
        running(wall_now - timedelta(hours=3), "18:30"),
        running(wall_now - timedelta(hours=2), "20:00"),
        running(wall_now - timedelta(minutes=1), "19:00"),
    )  # fmt: skip
    began = wall_now - timedelta(hours=3)
    first, second = began + timedelta(minutes=29), began + timedelta(minutes=31, seconds=2)
    last = wall_now - timedelta(minutes=5)
    moments = {first: "18:59", second: "19:01:02", last: "21:55"}
    for moment, local in moments.items():
        assert simulated.to_event(moment, "wall") == at(local)
    # Doar telefoane reale, cu ora reală. Ultimul trimis (21:55) și cel dinaintea lui (19:01:02,
    # sub aceeași ancoră ca 18:59) sunt în viitor; rămâne 18:59, acum două minute.
    events = [wall(first, enter(PERIMETER, "18:59")), wall(second, seen("19:01"))]
    night.phones(10, *events, wall(last, seen("21:55")), virtual=False)
    assert freshness(night.get(ROUTE)) == (stamp("18:59"), 120, visible(10))


def test_a_phone_with_only_future_moments_counts_nowhere(night, monkeypatch, wall_now):
    moved_back(monkeypatch, wall_now)
    sent = wall_now - timedelta(minutes=5)
    night.phones(10, wall(sent, enter(PERIMETER, "21:55")), virtual=True)
    data = night.get(ROUTE)
    assert freshness(data) == (None, None, NOBODY)
    # Ceasul mutat înapoi este simulat, deci răspunsul rămâne simulat.
    assert data["simulated"] is True


def test_wall_moments_without_a_move_back_are_unchanged(night, monkeypatch):
    # Ceasul merge de o oră reală, de la 22:00, cu ancora pusă la 0,3 secunde după o secundă
    # întreagă și citit la 0,2 secunde după alta: acum este 22:59:59,9, rotunjit la 22:59:59.
    whole = datetime.now(UTC).replace(microsecond=0)
    anchor = running(whole + timedelta(milliseconds=300), "22:00")
    simulated = use(monkeypatch, whole + timedelta(hours=1, milliseconds=200), anchor)
    assert simulated.now == at("22:59:59")
    # Un moment real de acum două minute cade la 22:57:59,7.
    sent = whole + timedelta(minutes=58)
    night.phones(10, enter(PERIMETER, "22:00"), wall(sent, seen("22:58")), virtual=False)
    assert freshness(night.get(ROUTE)) == (stamp("22:57:59"), 119, visible(10))
    # Ultima secundă reală întreagă cade la 22:59:59,7, după `now`, dar în toleranță: este „acum”.
    latest = wall(whole + timedelta(hours=1), seen("23:00"))
    night.phones(10, enter(PERIMETER, "22:00"), latest, virtual=False)
    assert freshness(night.get(ROUTE)) == (stamp("22:59:59"), 0, visible(20))
