"""The headless scoreboard (`festflow-sim score`): reproducible figures, stored baselines,
the timeline, and figures small enough to check by hand."""

from __future__ import annotations

import hashlib
import json
import shutil
from functools import cache

import pytest

from festflow_sim import cli, score
from festflow_sim.engine import Engine
from festflow_sim.engine.scenario import local_to_t

BASELINES = sorted(score.BASELINE_DIR.glob("*.json"))
CUMULATIVE = [k for k in score.TIMELINE_KEYS if k not in ("coverage_mean", "avg_response_s")]


@cache
def evening(scenario: str, dispatcher: bool) -> tuple[Engine, score.Samples, dict]:
    """One whole evening per scenario and dispatcher setting, shared by the tests."""
    engine, samples = score.run_evening(scenario, {"dispatcher": dispatcher})
    return engine, samples, score.score(engine, samples)


def provocari(dispatcher: bool = True) -> dict:
    return evening("seara-provocari", dispatcher)[2]


def digest(e: Engine) -> str:
    """As `tests/test_engine.py::digest`: frame, totals, zone counts and gate totals."""
    h = hashlib.sha256(e.frame(reported=True))
    h.update(
        json.dumps(
            [e.status()["totals"], e.ev_counts, e.zone_people, [g.in_total for g in e.gates]],
            sort_keys=True,
        ).encode()
    )
    return h.hexdigest()


def wave_evening(count: int, lanes: int, until: float = 3 * 3600.0) -> tuple[Engine, dict]:
    """An empty site with one wave at the west gate at 17:10, nobody staffing the gates."""
    script = [
        (0.0, {"cmd": "gate", "id": "poarta-vest", "lanes": lanes}),
        (600.0, {"cmd": "wave", "count": count, "gate": "poarta-vest", "spread_s": 0}),
    ]
    engine, samples = score.run_evening(
        "teren-gol", {"staff_gate": 0}, until_t=until, script=script
    )
    return engine, score.score(engine, samples)


# ---------------------------------------------------------------------- baselines


def test_baselines_exist():
    names = {p.name for p in BASELINES}
    assert {"seara-provocari.on.json", "seara-provocari.off.json"} <= names


@pytest.mark.parametrize("path", BASELINES, ids=[p.name for p in BASELINES])
def test_baseline_reproduces(path):
    scenario, mode = score.baseline_key(path)
    engine, samples, result = evening(scenario, mode == "on")
    assert score.dumps(result) == path.read_text(encoding="utf-8")


def test_check_baselines_detects_a_change(tmp_path, monkeypatch):
    monkeypatch.setattr(score, "evening_score", lambda s, o: evening(s, o["dispatcher"])[2])
    for path in BASELINES:
        if path.name.startswith("seara-provocari."):
            shutil.copy(path, tmp_path / path.name)
    assert score.check_baselines(tmp_path) == {}
    edited = tmp_path / "seara-provocari.on.json"
    data = json.loads(edited.read_text(encoding="utf-8"))
    data["staff"]["moves"] += 1
    data["timeline"]["data"]["entered"][3] += 1
    edited.write_text(score.dumps(data), encoding="utf-8")
    assert score.check_baselines(tmp_path) == {
        "seara-provocari.on.json": ["staff.moves", "timeline.data.entered"]
    }


def test_check_baselines_bad_name(tmp_path):
    (tmp_path / "seara-provocari.json").write_text("{}", encoding="utf-8")
    (tmp_path / "nu-exista.on.json").write_text("{}", encoding="utf-8")
    differing = score.check_baselines(tmp_path)
    assert sorted(differing) == ["nu-exista.on.json", "seara-provocari.json"]


def test_check_baselines_command(capsys, monkeypatch):
    """The command itself, on the stored files, with the evenings already run above."""
    monkeypatch.setattr(score, "evening_score", lambda s, o: evening(s, o["dispatcher"])[2])
    assert cli.main(["score", "--check-baselines"]) == 0
    assert "seara-provocari.on.json" in capsys.readouterr().out


# ---------------------------------------------------------------------- determinism


def test_same_evening_twice_same_text():
    engine, samples = score.run_evening("seara-provocari", {"dispatcher": True})
    assert score.dumps(score.score(engine, samples)) == score.dumps(provocari())


@pytest.mark.parametrize("dispatcher", [True, False], ids=["on", "off"])
def test_sampling_does_not_change_the_evening(dispatcher):
    """Sampled on the 60-second grid against one straight run to the end, nothing read."""
    sampled = evening("seara-provocari", dispatcher)[0]
    plain = score.build_engine("seara-provocari", {"dispatcher": dispatcher})
    plain.run_until(plain.end_t)
    assert plain.t == sampled.t
    assert digest(plain) == digest(sampled)


# ---------------------------------------------------------------------- the dispatcher


def test_dispatcher_off_against_on():
    on, off = provocari(True), provocari(False)
    assert off["dispatcher"] is False and on["dispatcher"] is True
    assert off["staff"]["moves"] == 0
    assert on["staff"]["moves"] > 0
    assert on["staff"]["uncovered_staff_minutes"] < off["staff"]["uncovered_staff_minutes"]
    assert on["incidents"]["failed"] <= off["incidents"]["failed"]


def test_incident_list_agrees_with_the_engine():
    for dispatcher in (True, False):
        engine, _, result = evening("seara-provocari", dispatcher)
        incidents = result["incidents"]
        assert len(incidents["list"]) == 7
        engine_score = engine.staffing_status()["score"]
        for state in ("resolved", "failed", "cleared"):
            listed = sum(1 for c in incidents["list"] if c["state"] == state)
            assert listed == incidents[state] == engine_score[f"challenges_{state}"]
        starts = [(c["started_t"], c["id"]) for c in incidents["list"]]
        assert starts == sorted(starts)
        assert result["consistency"] == {"ok": True, "failed": []}


def test_whole_evening_figures_follow_their_definitions():
    engine, samples, result = evening("seara-provocari", True)
    data = engine.series(None)["data"]
    assert result["until_t"] == engine.end_t
    assert result["people"]["entered"] == engine.arrivals
    assert result["people"]["peak_inside"] == max(data["inside"])
    gates = [g.info.id for g in engine.gates]
    assert sorted(result["gates"]["by_gate"]) == sorted(gates)
    for gid in gates:
        row = result["gates"]["by_gate"][gid]
        assert row["queue_person_minutes"] == sum(data[f"queue:{gid}"])
        assert row["peak_queue"] == max(data[f"queue:{gid}"])
    # Entrance person-minutes: the queues plus the minutes lost walking round a closed gate
    # (the 00:20 gate failure sends a few people round), read from the engine's raw series.
    diverted = data["gate_diverted_person_minutes"][int(result["until_t"] // 60) - 1]
    assert diverted > 0
    assert result["gates"]["diverted_person_minutes"] == diverted
    assert result["gates"]["queue_person_minutes"] == round(
        sum(sum(data[f"queue:{gid}"]) for gid in gates) + diverted, 1
    )
    # Coverage: the per-minute series from 18:00 (t = 3600) to closing (06:00), excluded.
    window = [v for i, v in enumerate(data["coverage"]) if 3600 <= 60 * (i + 1) < 46800]
    assert len(window) == 720
    assert result["staff"]["coverage_mean"] == round(sum(window) / len(window), 3)
    # Stands: only the lines that are served, and every row lands in one zone.
    kinds = {k: v for k, v in result["stands"]["by_kind"].items()}
    assert set(kinds) == {"drink", "food", "toilet", "shop"}
    assert result["stands"]["served"] == sum(k["served"] for k in kinds.values())
    by_zone_served = sum(
        c["served"] for z in result["stands"]["by_zone"].values() for c in z.values()
    )
    assert by_zone_served == result["stands"]["served"]
    assert "perimetru" in result["stands"]["by_zone"]
    assert result["simulated"] is True


# ---------------------------------------------------------------------- by hand


@pytest.mark.parametrize("count,lanes", [(300, 1), (600, 2)])
def test_one_wave_by_hand(count, lanes):
    engine, result = wave_evening(count, lanes)
    gate = result["gates"]["by_gate"]["poarta-vest"]
    queue = engine.series(["queue:poarta-vest"])["data"]["queue:poarta-vest"]
    assert result["people"]["entered"] == count
    assert gate["entered"] == count
    assert gate["queue_person_minutes"] == sum(queue)
    assert gate["peak_queue"] <= count
    assert result["staff"]["moves"] == 0
    # Everyone queues at once and the gate lets 25 a minute through each lane: the queue
    # falls in a straight line to zero in count / rate minutes, a triangle.
    rate = 25 * lanes
    triangle = count * (count / rate) / 2
    assert gate["queue_person_minutes"] == pytest.approx(triangle, rel=0.15)
    # The total also counts the Arena gate, where some of the wave queue later on.
    by_gate = result["gates"]["by_gate"]
    series = engine.series(["gate_diverted_person_minutes"])["data"]
    diverted = series["gate_diverted_person_minutes"][-1]
    assert diverted == result["gates"]["diverted_person_minutes"] == 0.0  # no gate closed
    assert result["gates"]["queue_person_minutes"] == round(
        sum(g["queue_person_minutes"] for g in by_gate.values()) + diverted, 1
    )


def test_refused_command_is_reported():
    script = [
        (300.0, {"cmd": "gate", "id": "nu-exista", "open": False}),
        (900.0, {"cmd": "wave", "count": 20, "gate": "poarta-vest", "spread_s": 0}),
    ]
    engine, samples = score.run_evening("teren-gol", None, until_t=3600.0, script=script)
    result = score.score(engine, samples)
    assert result["refused"] == [
        {
            "t": 300.0,
            "command": {"cmd": "gate", "id": "nu-exista", "open": False},
            "message": "poartă necunoscută: nu-exista",
        }
    ]
    assert result["until_t"] == 3600.0
    assert result["people"]["entered"] == 20


def test_script_command_applied_at_its_time():
    wave = {"cmd": "wave", "count": 50, "zone": "beraria", "dest": "beraria", "stay_min": 600}
    script = [(1830.0, wave)]
    engine, samples = score.run_evening("teren-gol", None, until_t=2400.0, script=script)
    zone = engine.series(["zone:beraria"])["data"]["zone:beraria"]
    assert zone[29] == 0  # 17:30, before the command
    assert zone[30] == 50  # 17:31, after it
    assert engine.waves[1]["created_t"] == 1830.0


def test_callable_dispatches_a_staff_member():
    """A command computed from the engine at its time: staff ids exist only in the run."""
    seen = {}

    def send_first_guard(engine):
        guard = next(s for s in engine.staffing_status()["staff"] if s["role"] == "securitate")
        seen["id"], seen["t"] = guard["id"], engine.t
        return {"cmd": "staff", "action": "dispatch", "ids": [guard["id"]], "gate": "poarta-est"}

    engine, samples = score.run_evening(
        "teren-gol", {"staff_security": 2}, until_t=3600.0, script=[(1500.0, send_first_guard)]
    )
    assert seen["t"] == 1500.0
    assert samples.refused == []
    guard = engine.inspect({"agent": seen["id"]})
    assert guard["post"] == "poarta-est" and guard["pinned"] is True
    assert {
        "t": 1500.0,
        "cmd": "staff",
        "action": "dispatch",
        "ids": [seen["id"]],
        "gate": "poarta-est",
    } in engine.command_log


def test_callable_returning_a_list_or_none():
    calls = []

    def two(engine):
        calls.append(engine.t)
        return [
            {"cmd": "gate", "id": "poarta-vest", "lanes": 3},
            {"cmd": "gate", "id": "nu-exista", "open": False},
            {"cmd": "wave", "count": 40, "gate": "poarta-vest", "spread_s": 0},
        ]

    def nothing(engine):
        calls.append(engine.t)
        return None

    def empty(engine):
        calls.append(engine.t)
        return []

    script = [(120.0, nothing), (600.0, two), (600.0, empty), (900.0, nothing)]
    engine, samples = score.run_evening("teren-gol", None, until_t=1800.0, script=script)
    result = score.score(engine, samples)
    assert calls == [120.0, 600.0, 600.0, 900.0]
    assert engine.gates[engine.world.gate_index["poarta-vest"]].lanes == 3
    assert result["people"]["entered"] == 40
    assert result["refused"] == [
        {
            "t": 600.0,
            "command": {"cmd": "gate", "id": "nu-exista", "open": False},
            "message": "poartă necunoscută: nu-exista",
        }
    ]
    assert [c["cmd"] for c in engine.command_log] == ["gate", "wave"]


def test_script_time_must_not_decrease():
    script = [(600.0, {"cmd": "mode", "mode": "auto"}), (300.0, lambda engine: None)]
    with pytest.raises(ValueError):
        score.run_evening("teren-gol", None, until_t=1800.0, script=script)


def test_over_capacity_minutes():
    """50 people put in the Beer garden at 17:10; at 17:40 its capacity drops to 20."""
    wave = {"cmd": "wave", "count": 50, "zone": "beraria", "dest": "beraria", "stay_min": 600}
    lower = {"cmd": "zone", "id": "beraria", "capacity": 20}
    engine, samples = score.run_evening(
        "teren-gol", None, until_t=3 * 3600.0, script=[(600.0, wave), (2400.0, lower)]
    )
    result = score.score(engine, samples)
    zone = engine.series(["zone:beraria"])["data"]["zone:beraria"]
    above = [60 * (i + 1) for i, v in enumerate(zone) if v > 20]
    # The capacity at the end of the run applies to every minute, also those before the
    # command: the 50 are inside from the first minute after the wave, 17:11, and some
    # stay above 20 for a while after 17:40, then the garden empties below it.
    assert above[0] == 660
    assert max(above) > 2400
    assert zone[-1] <= 20
    assert result["zones"]["over_capacity_minutes"] == len(above)
    assert result["zones"]["peak"]["beraria"] == 50
    # The same evening without the lower capacity never goes above.
    engine, samples = score.run_evening(
        "teren-gol", None, until_t=3 * 3600.0, script=[(600.0, wave)]
    )
    assert score.score(engine, samples)["zones"]["over_capacity_minutes"] == 0


# ---------------------------------------------------------------------- the timeline


def test_timeline_last_point_is_the_final_score():
    for dispatcher in (True, False):
        result = provocari(dispatcher)
        last = score.score_at(result, result["until_t"])
        assert last["t"] == result["timeline"]["last_t"] == result["until_t"]
        assert last == {"t": result["until_t"], **score.final_figures(result)}


def test_timeline_is_non_decreasing():
    result = provocari()
    timeline = result["timeline"]
    assert timeline["step_s"] == 600 and timeline["t0"] == 600
    assert timeline["keys"] == list(score.TIMELINE_KEYS)
    assert len(timeline["data"]["entered"]) == 48600 // 600
    for key in CUMULATIVE:
        values = timeline["data"][key]
        assert all(a <= b for a, b in zip(values, values[1:], strict=False)), key
    assert timeline["data"]["coverage_mean"][4] == 1.0  # 17:50, before the evening
    # The mean response time is null until someone answers a challenge (19:30 the first).
    response = timeline["data"]["avg_response_s"]
    first = next(i for i, v in enumerate(response) if v is not None)
    assert 600 * (first + 1) > local_to_t("19:30")
    assert all(v is not None for v in response[first:])
    assert all(v is None for v in provocari(False)["timeline"]["data"]["avg_response_s"])


def test_timeline_prefix_with_until():
    until = local_to_t("21:05")
    engine, samples = score.run_evening("seara-provocari", {"dispatcher": True}, until_t=until)
    part = score.score(engine, samples)
    whole = provocari()
    assert part["until_t"] == until
    assert part["timeline"]["last_t"] == until
    n = int(until // 600)
    assert len(part["timeline"]["data"]["entered"]) == n + 1
    for key in score.TIMELINE_KEYS:
        assert part["timeline"]["data"][key][:n] == whole["timeline"]["data"][key][:n], key
    assert score.score_at(part, until) == {"t": until, **score.final_figures(part)}


def test_score_at():
    result = provocari()
    data = result["timeline"]["data"]
    assert score.score_at(result, 0.0) is None
    assert score.score_at(result, 599.9) is None
    first = score.score_at(result, 600.0)
    assert first == {"t": 600.0, **{k: data[k][0] for k in score.TIMELINE_KEYS}}
    assert score.score_at(result, 1199.0) == first
    assert score.score_at(result, 1200.0)["t"] == 1200.0
    assert score.score_at(result, local_to_t("22:15"))["t"] == local_to_t("22:10")
    after = score.score_at(result, 10 * result["until_t"])
    assert after["t"] == result["until_t"]
    assert after["entered"] == result["people"]["entered"]


def test_short_run_timeline():
    engine, samples = score.run_evening("teren-gol", None, until_t=450.0)
    result = score.score(engine, samples)
    assert result["timeline"]["last_t"] == 450.0
    assert len(result["timeline"]["data"]["entered"]) == 1
    assert score.score_at(result, 449.0) is None
    assert score.score_at(result, 450.0)["t"] == 450.0


# ---------------------------------------------------------------------- the command


def broken(self):
    """In place of `Engine.check_consistency`: one failed error check, one warning."""
    return {
        "ok": False,
        "checked_t": self.t,
        "checks": [
            {
                "id": "conservation",
                "label": "x",
                "ok": False,
                "detail": "stricat",
                "severity": "error",
            },
            {"id": "capacity", "label": "y", "ok": False, "detail": "plin", "severity": "warn"},
        ],
    }


def test_until_stops_there(capsys):
    assert (
        cli.main(["score", "--scenario", "teren-gol", "--dispatcher", "off", "--until", "21:00"])
        == 0
    )
    out = capsys.readouterr().out
    result = json.loads(out)
    assert result["until_t"] == local_to_t("21:00") == 14400.0
    assert result["timeline"]["last_t"] == 14400.0
    assert result["overrides"] == {"dispatcher": False}


def test_stdout_is_json_only(capsys):
    code = cli.main(["score", "--scenario", "teren-gol", "--dispatcher", "on", "--set", "seed=7"])
    captured = capsys.readouterr()
    assert code == 0
    result = json.loads(captured.out)
    assert captured.out == score.dumps(result)
    assert result["seed"] == 7 and result["dispatcher"] is True
    assert result["overrides"] == {"dispatcher": True, "seed": 7}
    assert "teren-gol" in captured.err  # progress goes to standard error


def test_out_writes_the_file_and_nothing_on_stdout(tmp_path, capsys):
    path = tmp_path / "score.json"
    code = cli.main(
        [
            "score",
            "--scenario",
            "teren-gol",
            "--dispatcher",
            "off",
            "--until",
            "18:00",
            "--out",
            str(path),
        ]
    )
    assert code == 0
    assert capsys.readouterr().out == ""
    assert json.loads(path.read_text(encoding="utf-8"))["until_t"] == 3600.0


@pytest.mark.parametrize(
    "args",
    [
        ["--dispatcher", "off", "--set", "nu_exista=1"],
        ["--dispatcher", "off", "--set", "people=abc"],
        ["--dispatcher", "off", "--set", "people"],
        ["--dispatcher", "off", "--until", "25:00"],
        ["--dispatcher", "off", "--until", "07:00"],
        ["--dispatcher", "off", "--until", "18:00", "--write-baseline"],
        ["--dispatcher", "off", "--set", "seed=3", "--write-baseline"],
    ],
)
def test_bad_arguments_exit_2(args, capsys):
    with pytest.raises(SystemExit) as raised:
        code = cli.main(["score", "--scenario", "teren-gol", *args])
        raise SystemExit(code)
    assert raised.value.code == 2
    assert capsys.readouterr().out == ""


def test_unknown_scenario_exits_2(capsys):
    assert cli.main(["score", "--scenario", "nu-exista", "--dispatcher", "on"]) == 2


def test_write_baseline(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(score, "BASELINE_DIR", tmp_path)
    assert (
        cli.main(["score", "--scenario", "teren-gol", "--dispatcher", "off", "--write-baseline"])
        == 0
    )
    written = tmp_path / "teren-gol.off.json"
    assert written.read_text(encoding="utf-8") == capsys.readouterr().out
    assert score.baseline_key(written) == ("teren-gol", "off")
    assert cli.main(["score", "--check-baselines"]) == 0


def test_failed_consistency_check_exits_1(monkeypatch, capsys):
    monkeypatch.setattr(Engine, "check_consistency", broken)
    code = cli.main(["score", "--scenario", "teren-gol", "--dispatcher", "off", "--until", "19:00"])
    result = json.loads(capsys.readouterr().out)
    assert code == 1
    assert result["consistency"]["ok"] is False
    # Every 30 simulated minutes and at the end; warnings are not failures.
    assert [f["t"] for f in result["consistency"]["failed"]] == [1800.0, 3600.0, 5400.0, 7200.0]
    assert {f["id"] for f in result["consistency"]["failed"]} == {"conservation"}
    assert result["consistency"]["failed"][0]["detail"] == "stricat"


def test_out_that_cannot_be_written_exits_2(tmp_path, capsys, monkeypatch):
    ran = []
    monkeypatch.setattr(score, "run_evening", lambda *a, **k: ran.append(a))
    base = ["score", "--scenario", "teren-gol", "--dispatcher", "off", "--out"]
    for target in (tmp_path / "nu-exista" / "score.json", tmp_path):
        assert cli.main([*base, str(target)]) == 2
        captured = capsys.readouterr()
        assert captured.out == ""
        assert "eroare: --out" in captured.err
    locked = tmp_path / "blocat"
    locked.mkdir()
    locked.chmod(0o500)
    try:
        assert cli.main([*base, str(locked / "score.json")]) == 2
        assert "nu se poate scrie" in capsys.readouterr().err
    finally:
        locked.chmod(0o700)
    assert ran == []  # refused before the evening runs


def test_challenges_cleared_by_hand():
    """A medical emergency cleared as soon as it starts, a blocked gate cleared mid-way,
    and one left alone: with nobody to send, it is lost (counted, unlike the other two)."""

    def clear(kind):
        def run(engine):
            open_ = [c for c in engine.challenges_status() if c["kind"] == kind]
            return {"cmd": "challenge_clear", "id": open_[-1]["id"]}

        return run

    script = [
        (600.0, {"cmd": "challenge", "kind": "medical", "zone": "arena"}),
        (600.0, clear("medical")),
        (
            1200.0,
            {"cmd": "challenge", "kind": "gate_failure", "gate": "poarta-est", "duration_s": 900},
        ),
        (1650.0, clear("gate_failure")),
        (2400.0, {"cmd": "challenge", "kind": "medical", "zone": "beraria"}),
    ]
    engine, samples = score.run_evening("teren-gol", None, until_t=2 * 3600.0, script=script)
    result = score.score(engine, samples)
    states = {c["kind"] + str(c["id"]): c["state"] for c in result["incidents"]["list"]}
    assert states == {"medical1": "cleared", "gate_failure2": "cleared", "medical3": "failed"}
    counters = engine.staffing_status()["score"]
    assert result["incidents"]["cleared"] == counters["challenges_cleared"] == 2
    assert result["incidents"]["resolved"] == counters["challenges_resolved"] == 0
    assert result["incidents"]["failed"] == counters["challenges_failed"] == 1
    assert result["refused"] == []
    assert result["consistency"] == {"ok": True, "failed": []}


def test_incident_mismatch_is_a_failed_check(monkeypatch, capsys):
    """Forget the sampled challenges: the list no longer agrees with the engine."""
    real = score.run_evening

    def forgetful(*args, **kwargs):
        engine, samples = real(*args, **kwargs)
        samples.challenges.clear()
        return engine, samples

    monkeypatch.setattr(score, "run_evening", forgetful)
    code = cli.main(
        ["score", "--scenario", "seara-provocari", "--dispatcher", "on", "--until", "20:00"]
    )
    captured = capsys.readouterr()
    result = json.loads(captured.out)
    assert code == 1
    assert result["incidents"]["resolved"] == 1 and result["incidents"]["list"] == []
    assert result["consistency"] == {
        "ok": False,
        "failed": [{"t": 10800.0, "id": "incidents", "detail": "resolved: 0 în listă, 1 în motor"}],
    }
    assert "incidents" in captured.err


def test_exactly_at_capacity_is_not_over():
    wave = {"cmd": "wave", "count": 50, "zone": "beraria", "dest": "beraria", "stay_min": 600}
    for capacity, expected_over in ((50, False), (49, True)):
        script = [(600.0, wave), (900.0, {"cmd": "zone", "id": "beraria", "capacity": capacity})]
        engine, samples = score.run_evening("teren-gol", None, until_t=3600.0, script=script)
        zone = engine.series(["zone:beraria"])["data"]["zone:beraria"]
        at_fifty = sum(1 for v in zone if v == 50)
        assert at_fifty >= 5  # the whole wave stays a few minutes
        over = score.score(engine, samples)["zones"]["over_capacity_minutes"]
        assert over == (at_fifty if expected_over else 0)


def test_write_baseline_refuses_a_failed_run(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(score, "BASELINE_DIR", tmp_path)
    monkeypatch.setattr(Engine, "check_consistency", broken)
    args = ["score", "--scenario", "teren-gol", "--dispatcher", "off", "--write-baseline"]
    assert cli.main(args) == 1
    assert list(tmp_path.iterdir()) == []
    assert "nu s-a scris" in capsys.readouterr().err


def test_write_baseline_refuses_refused_commands(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(score, "BASELINE_DIR", tmp_path)
    real = score.run_evening

    def with_refusal(*args, **kwargs):
        script = [(60.0, {"cmd": "gate", "id": "nu-exista", "open": False})]
        return real(*args, **kwargs, script=script)

    monkeypatch.setattr(score, "run_evening", with_refusal)
    args = ["score", "--scenario", "teren-gol", "--dispatcher", "off", "--write-baseline"]
    assert cli.main(args) == 1
    assert list(tmp_path.iterdir()) == []
    err = capsys.readouterr().err
    assert "comandă refuzată la t=60" in err and "nu s-a scris" in err


@pytest.mark.parametrize(
    "extra",
    [
        ["--scenario", "seara-provocari"],
        ["--dispatcher", "on"],
        ["--set", "seed=3"],
        ["--until", "21:00"],
        ["--out", "x.json"],
        ["--write-baseline"],
    ],
)
def test_check_baselines_takes_no_other_option(extra, capsys):
    assert cli.main(["score", "--check-baselines", *extra]) == 2
    assert capsys.readouterr().out == ""


@pytest.mark.parametrize("make", [False, True], ids=["missing", "empty"])
def test_check_baselines_with_nothing_to_check(make, tmp_path, monkeypatch, capsys):
    directory = tmp_path / "baselines"
    if make:
        directory.mkdir()
    monkeypatch.setattr(score, "BASELINE_DIR", directory)
    assert cli.main(["score", "--check-baselines"]) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "niciun reper" in captured.err


@pytest.mark.parametrize("args", [["--dispatcher", "on"], ["--scenario", "teren-gol"]])
def test_scenario_and_dispatcher_are_required(args, capsys):
    assert cli.main(["score", *args]) == 2
    assert capsys.readouterr().out == ""


# ---------------------------------------------------------------------- live totals


@pytest.mark.parametrize("dispatcher", [True, False], ids=["on", "off"])
def test_totals_now_equals_the_timeline_point(dispatcher):
    """`totals_now` on a live engine, read at every 600-second grid point of a headless
    run (a callable in the script runs at that instant, before the sample), equals the
    timeline point the score keeps for it."""
    seen: dict[float, dict] = {}

    def read(engine: Engine) -> None:
        seen[engine.t] = score.totals_now(engine)

    script = [(float(t), read) for t in range(600, 48601, 600)]
    engine, samples = score.run_evening(
        "seara-provocari", {"dispatcher": dispatcher}, script=script
    )
    result = score.score(engine, samples)
    assert len(seen) == 81 and samples.refused == []
    for t, live in seen.items():
        point = score.score_at(result, t)
        assert point["t"] == t
        assert live == {k: point[k] for k in score.TIMELINE_KEYS}, t
    assert result == provocari(dispatcher)  # reading it did not change the evening
