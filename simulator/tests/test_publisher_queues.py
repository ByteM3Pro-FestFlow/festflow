"""The queue sensors' readings: when a sensor reports, and how the publisher sends them
to `POST /v1/queue-readings`."""

from __future__ import annotations

import time
import uuid

from festflow_sim import publisher as publisher_mod
from festflow_sim.engine.queues import KINDS, report_due
from festflow_sim.publisher import QUEUE_BATCH, QUEUE_PATH, Publisher
from festflow_sim.server import ControlRoom
from test_engine import at, digest, make
from test_server import FakeApi, wait_for


def reading(poi: str, waiting: int = 0, tag: str = "") -> dict:
    return {
        "reading_id": f"{tag}{poi}-{uuid.uuid4()}",
        "poi_id": poi,
        "measured_at": "2025-07-12T18:40:00Z",
        "time_basis": "event",
        "waiting": waiting,
        "virtual": True,
    }


def queue_calls(api: FakeApi) -> list[list[dict]]:
    return [b["readings"] for _, p, b, _ in api.calls if p == QUEUE_PATH]


def test_a_sensor_reports_every_30_seconds_at_once_on_a_change_and_rarely_when_empty():
    assert report_due(0, None, 0.0)  # never reported
    assert not report_due(6, 5, 29.0) and report_due(6, 5, 30.0)  # the usual pace
    assert report_due(8, 5, 0.0) and report_due(2, 5, 1.0)  # moved by three: at once
    assert not report_due(7, 5, 10.0)
    assert not report_due(0, 0, 90.0) and report_due(0, 0, 120.0)  # empty and unchanged
    assert report_due(0, 2, 30.0) and report_due(1, 0, 30.0)  # just emptied, just began


def test_the_engine_reports_every_queue_with_the_contract_fields_through_an_outage():
    e = make("seara-demo", emit=True)
    e.run_until(at("19:00"))
    e.command({"cmd": "incident", "kind": "network_outage", "duration_s": 900})
    before = len(e.queue_readings_outbox)
    e.run_until(at("19:15") - 1)
    assert e.network_down
    assert len(e.queue_readings_outbox) > before  # sensors are not phones: nothing is held
    e.run_until(at("19:30"))
    readings = e.queue_readings_outbox
    modes = {p.id: KINDS[p.category]["mode"] for p in e.stands}
    assert {r["poi_id"] for r in readings} == set(modes)  # every sensor, by its map id
    assert len({r["reading_id"] for r in readings}) == len(readings)
    assert all(uuid.UUID(r["reading_id"]).version == 4 for r in readings[:50])
    by_sensor: dict[str, list[dict]] = {}
    for r in readings:
        assert r["time_basis"] == "event" and r["virtual"] is True and r["waiting"] >= 0
        assert ("wait_seconds" in r) == (modes[r["poi_id"]] == "queue")
        by_sensor.setdefault(r["poi_id"], []).append(r)
    last = readings[-1]
    assert last["measured_at"] == e.iso(e.t - e.t % 30)  # on the event clock
    i = e.stand_index[last["poi_id"]]
    assert last["waiting"] == int(e.q_len[i])
    gaps = {30: 0, 120: 0}
    for mine in by_sensor.values():
        for a, b in zip(mine, mine[1:], strict=False):
            gap = time.mktime(time.strptime(b["measured_at"], "%Y-%m-%dT%H:%M:%SZ")) - time.mktime(
                time.strptime(a["measured_at"], "%Y-%m-%dT%H:%M:%SZ")
            )
            if a["waiting"] > 0:
                assert gap == 30, (a, b)
            elif b["waiting"] == 0:  # empty and unchanged: only a sign of life
                assert gap == 120, (a, b)
            else:  # an empty queue is reported again as soon as someone joins it
                assert gap in (30, 60, 90, 120), (a, b)
            gaps[int(gap)] = gaps.get(int(gap), 0) + 1
    assert gaps[30] > 500 and gaps[120] > 100
    quiet = make("seara-demo")
    quiet.run_until(at("19:30"))
    assert digest(quiet) == digest(e)  # reporting changes nothing of the evening
    assert quiet.queue_readings_outbox == [] and quiet.q_len.tolist() == e.q_len.tolist()


def test_queue_readings_are_posted_in_requests_of_500_at_most_one_a_second():
    api = FakeApi()
    publisher = Publisher(api.url, "tok-test", "beach-please-2025", timeout=2.0)
    readings = [reading(f"stand-{k}", k % 7) for k in range(1200)]
    started = time.monotonic()
    publisher.offer([], [{"id": "e-1"}], [{"id": "r-1"}], readings)
    assert wait_for(lambda: publisher.stats()["queued"] == 0)
    elapsed = time.monotonic() - started
    publisher.close()
    calls = queue_calls(api)
    assert [len(batch) for batch in calls] == [QUEUE_BATCH, QUEUE_BATCH, 200]
    assert [r for batch in calls for r in batch] == readings  # as offered, in order
    assert elapsed >= 2.0  # three requests: two real seconds between first and last
    assert all(auth == "Bearer tok-test" for _, _, _, auth in api.calls)
    stats = publisher.stats()
    assert stats["sent_queue_readings"] == 1200
    assert (stats["sent_readings"], stats["sent_events"]) == (1, 1)  # counted apart


def test_past_one_request_only_the_newest_reading_of_each_sensor_waits():
    publisher = Publisher("http://127.0.0.1:9", "tok", "ev", wait_for_start=True)
    first = [reading(f"stand-{k % 100}", tag="a-") for k in range(QUEUE_BATCH)]
    publisher.offer([], [], [], first)
    newest = []
    for round_ in range(4):
        newest = [reading(f"stand-{k}", round_) for k in range(100)]
        publisher.offer([], [], [], newest)
    waiting = list(publisher.queue_readings)
    publisher.close()
    assert waiting[:QUEUE_BATCH] == first  # may be on the wire: never touched
    assert waiting[QUEUE_BATCH:] == newest


def test_an_api_without_the_endpoint_does_not_stop_the_rest(monkeypatch, capsys):
    monkeypatch.setattr(publisher_mod, "QUEUE_MISSING_RETRY_S", 1.5)
    api = FakeApi()
    api.missing = {QUEUE_PATH}
    publisher = Publisher(api.url, "tok", "beach-please-2025", timeout=2.0)
    publisher.offer([{"device_id": "d"}], [{"id": "e-0"}], [{"id": "r-0"}], [reading("bar-1")])
    assert wait_for(lambda: publisher.stats()["sent_events"] == 1)
    for k in range(1, 6):  # the rest keeps leaving, at its usual pace
        publisher.offer([], [{"id": f"e-{k}"}], [], [reading("bar-1", k)])
        assert wait_for(lambda k=k: publisher.stats()["sent_events"] == k + 1, seconds=1.0)
    stats = publisher.stats()
    assert stats["online"] and stats["errors"] == 1 and stats["sent_queue_readings"] == 0
    assert QUEUE_PATH in stats["last_error"] and "404" in stats["last_error"]
    assert api.missing_calls == 1  # backed off: not once per pass
    api.missing = set()  # the backend was updated
    assert wait_for(lambda: publisher.stats()["sent_queue_readings"] == 6, seconds=5.0)
    publisher.close()
    assert [r["waiting"] for batch in queue_calls(api) for r in batch] == [0, 1, 2, 3, 4, 5]
    said = [line for line in capsys.readouterr().out.splitlines() if "404" in line]
    assert len(said) == 1 and "citirile de coadă" in said[0]  # once, in Romanian


def test_a_new_run_sends_no_queue_reading_of_the_old_one():
    api = FakeApi()
    publisher = Publisher(
        api.url, "tok", "beach-please-2025", timeout=2.0, reset_remote=True, wait_for_start=True
    )
    publisher.offer([], [], [], [reading("bar-1", 9, tag="old-")])
    publisher.reset()
    publisher.offer([{"device_id": "d"}], [], [], [reading("bar-1", 2, tag="new-")])
    publisher.release()
    assert wait_for(lambda: publisher.stats()["sent_queue_readings"] == 1)
    publisher.close()
    assert [r["waiting"] for batch in queue_calls(api) for r in batch] == [2]
    paths = api.paths()
    assert paths.index("/v1/simulation/reset") < paths.index("/v1/simulation/devices")
    assert paths.index("/v1/simulation/devices") < paths.index(QUEUE_PATH)


def test_the_control_room_publishes_the_queues_of_the_run_and_drops_them_on_restart():
    api = FakeApi()
    publisher = Publisher(api.url, "tok", "beach-please-2025", timeout=2.0)
    room = ControlRoom("seara-mica", publisher)
    client = object()
    room.handle(client, {"cmd": "step", "seconds": 300})
    stands = {p.id for p in room.engine.stands}
    assert wait_for(lambda: len(queue_calls(api)) >= 1)
    sent = [r for batch in queue_calls(api) for r in batch]
    assert {r["poi_id"] for r in sent} <= stands and len(sent) >= len(stands)
    assert room.status()["publisher"]["sent_queue_readings"] >= len(stands)
    room.handle(client, {"cmd": "step", "seconds": 600})
    assert room.engine.queue_readings_outbox == []  # handed over
    room.handle(client, {"cmd": "restart", "scenario": "seara-mica"})
    assert len(publisher.queue_readings) == 0  # nothing stale waits for the new run
    publisher.close()
