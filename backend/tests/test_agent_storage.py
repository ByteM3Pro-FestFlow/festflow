"""Tabelele agentului de operațiuni: doar stocarea, fără rute și fără servicii.

Rândurile se scriu direct în bază, cu cele mai puține coloane cu care trece un rând bun; un test
schimbă apoi o singură valoare. Momentele sunt din seara de 12 iulie 2025, ca în celelalte teste.
"""

from datetime import UTC, datetime
from uuid import uuid4

import psycopg
import pytest
from psycopg.types.json import Jsonb
from sqlalchemy import create_engine, delete, insert, select, update

from festflow import models
from tests.conftest import run_command

EVENT = "beach-please-2025"
MOMENT = "2025-07-12T19:00:00Z"  # 22:00, ora locală
MINE = "e94ea4d51ce6"  # migrarea tabelelor agentului
BEFORE = "8d2f6b1a4c57"  # migrarea dinaintea ei

TABLES = {
    "operations_snapshots", "simulation_commands", "agent_decisions", "agent_decision_actions",
    "agent_policies", "agent_state", "situation_problems",
}  # fmt: skip
# Secvența cerută și cea pe care PostgreSQL o face singur pentru coloana de identitate.
SEQUENCES = {"agent_decision_revision_seq", "simulation_commands_sequence_seq"}

LANES = {"kind": "set_gate_lanes", "gate_id": "poarta-vest", "lanes": 4}


def add(database, table, **values):
    """Scrie un rând. Numele coloanelor stau între ghilimele: unele sunt și cuvinte SQL."""
    columns = ", ".join(f'"{name}"' for name in values)
    marks = ", ".join(["%s"] * len(values))
    adapted = [Jsonb(value) if isinstance(value, dict | list) else value for value in values.values()]
    database.execute(f"INSERT INTO {table} ({columns}) VALUES ({marks})", adapted)


def refused(database, table, **values) -> str:
    """Numele constrângerii CHECK care a oprit rândul."""
    with pytest.raises(psycopg.errors.CheckViolation) as stopped:
        add(database, table, **values)
    return stopped.value.diag.constraint_name


def count(database, table) -> int:
    return database.execute(f"SELECT count(*) FROM {table}").fetchone()[0]


def snapshot(**changes):
    picture = {"event_id": EVENT, "run_id": "rulare-1", "as_of": MOMENT, "gates": []}
    return {"event_id": EVENT, "run_id": "rulare-1", "as_of": MOMENT, "picture": picture, **changes}


def command(**changes):
    return {"id": uuid4(), "event_id": EVENT, "issuer": "agent", "action": LANES, **changes}


def decision(**changes):
    return {
        "id": uuid4(), "event_id": EVENT, "kind": "action", "status": "proposed",
        "trigger": {"kind": "problem", "problem_id": "gate-understaffed:poarta-vest"},
        "summary": "Deschid două culoare la Poarta Vest.", "reasoning": "Coada crește de 10 minute.",
        "decided_at": MOMENT, "simulated": True, **changes,
    }  # fmt: skip


def step(decision_id, position=0, **changes):
    """O acțiune a unei decizii."""
    return {
        "id": uuid4(), "decision_id": decision_id, "position": position, "action": LANES,
        "summary": "Poarta Vest: 4 culoare.", "autonomy": "automatic", "status": "proposed", **changes,
    }  # fmt: skip


def policy(**changes):
    return {"id": uuid4(), "event_id": EVENT, "text": "Nu închide Poarta Vest.", **changes}


def problem(**changes):
    return {
        "event_id": EVENT, "problem_id": "gate-understaffed:poarta-vest", "kind": "gate_understaffed",
        "severity": 0.5, "first_seen_at": MOMENT, "last_seen_at": MOMENT, **changes,
    }  # fmt: skip


def revision(database, decision_id) -> int:
    row = database.execute("SELECT revision FROM agent_decisions WHERE id = %s", (decision_id,))
    return row.fetchone()[0]


def next_revision(database, decision_id) -> int:
    """Ce face un serviciu la fiecare schimbare a unei decizii."""
    row = database.execute(
        "UPDATE agent_decisions SET revision = nextval('agent_decision_revision_seq') "
        "WHERE id = %s RETURNING revision",
        (decision_id,),
    )
    return row.fetchone()[0]


# --- Migrarea ---


def tables(database) -> set[str]:
    rows = database.execute(
        "SELECT table_name FROM information_schema.tables "
        "WHERE table_schema = 'public' AND table_type = 'BASE TABLE'"
    )
    return {name for (name,) in rows}


def sequences(database) -> set[str]:
    rows = database.execute(
        "SELECT relname FROM pg_class WHERE relkind = 'S' AND relnamespace = 'public'::regnamespace"
    )
    return {name for (name,) in rows}


def columns(database) -> set[tuple]:
    """Coloanele tabelelor de dinaintea agentului, cu tot ce le descrie, fără poziție: o coloană
    adăugată de o migrare de după aceasta (`approach_zone_id`) primește altă poziție după
    coborâre și urcare."""
    rows = database.execute(
        "SELECT table_name, column_name, data_type, is_nullable, column_default "
        "FROM information_schema.columns WHERE table_schema = 'public'"
    )
    return {row for row in rows if row[0] not in TABLES}


def constraints(database) -> set[tuple]:
    rows = database.execute(
        "SELECT pg_class.relname, conname, pg_get_constraintdef(pg_constraint.oid) "
        "FROM pg_constraint JOIN pg_class ON pg_class.oid = conrelid "
        "WHERE connamespace = 'public'::regnamespace"
    )
    return {row for row in rows if row[0] not in TABLES}


def schema(database) -> tuple:
    return tables(database), sequences(database), columns(database), constraints(database)


def version(database) -> list[tuple]:
    return database.execute("SELECT version_num FROM alembic_version").fetchall()


def test_the_migration_goes_down_and_up_again(database, seeded_database):
    at_head = schema(database)
    zones = count(database, "zones")
    assert TABLES <= at_head[0] and SEQUENCES <= at_head[1]
    # Tabelele se șterg și cu rânduri în ele, iar o decizie a luat deja o valoare din secvență.
    chosen = decision()
    add(database, "agent_decisions", **chosen)
    add(database, "agent_decision_actions", **step(chosen["id"]))
    add(database, "agent_policies", **policy())

    # Orice s-ar întâmpla la mijloc, baza rămâne la `head` pentru testele de după.
    try:
        # Întâi până la migrarea aceasta, ca o migrare de mai târziu să nu încurce comparația.
        run_command(seeded_database, "alembic", "downgrade", MINE)
        assert version(database) == [(MINE,)]
        with_agent = schema(database)
        assert TABLES <= with_agent[0] and SEQUENCES <= with_agent[1]

        run_command(seeded_database, "alembic", "downgrade", BEFORE)
        assert version(database) == [(BEFORE,)]
        # Dispar exact cele șapte tabele și secvențele lor; restul schemei și datele demo rămân.
        without = schema(database)
        assert without[0] == with_agent[0] - TABLES
        assert without[1] == with_agent[1] - SEQUENCES
        assert without[2:] == with_agent[2:]
        assert count(database, "zones") == zones
    finally:
        run_command(seeded_database, "alembic", "upgrade", "head")

    assert schema(database) == at_head
    assert all(count(database, table) == 0 for table in TABLES)
    assert "No new upgrade operations" in run_command(seeded_database, "alembic", "check")


# --- Listele închise de valori ---


def test_commands_accept_only_the_listed_values(database):
    assert refused(database, "simulation_commands", **command(issuer="simulator")) == (
        "ck_simulation_commands_issuer"
    )
    assert refused(database, "simulation_commands", **command(purpose="redo")) == (
        "ck_simulation_commands_purpose"
    )
    assert refused(database, "simulation_commands", **command(status="done")) == (
        "ck_simulation_commands_status"
    )
    assert count(database, "simulation_commands") == 0

    for issuer in ("agent", "human"):
        add(database, "simulation_commands", **command(issuer=issuer))
    for purpose in ("apply", "undo"):
        add(database, "simulation_commands", **command(purpose=purpose))
    for status in ("pending", "applied", "refused", "expired"):
        add(database, "simulation_commands", **command(status=status))
    assert count(database, "simulation_commands") == 8
    # Fără alte valori, o comandă este de aplicat și așteaptă.
    chosen = command()
    add(database, "simulation_commands", **chosen)
    row = database.execute(
        "SELECT purpose, status, created_at IS NOT NULL, run_id, result, resolved_at "
        "FROM simulation_commands WHERE id = %s",
        (chosen["id"],),
    )
    assert row.fetchone() == ("apply", "pending", True, None, None, None)
    # Același id nu intră de două ori.
    with pytest.raises(psycopg.errors.UniqueViolation) as stopped:
        add(database, "simulation_commands", **command(id=chosen["id"]))
    assert stopped.value.diag.constraint_name == "uq_simulation_commands_id"


def test_decisions_accept_only_the_listed_values(database):
    assert refused(database, "agent_decisions", **decision(kind="alert")) == "ck_agent_decisions_kind"
    assert refused(database, "agent_decisions", **decision(status="done")) == (
        "ck_agent_decisions_status"
    )
    assert refused(database, "agent_decisions", **decision(mode="manual")) == "ck_agent_decisions_mode"
    assert count(database, "agent_decisions") == 0

    for kind in ("action", "no_action", "question"):
        add(database, "agent_decisions", **decision(kind=kind))
    statuses = (
        "proposed", "executing", "undoing", "applied", "undone", "refused", "failed", "rejected",
        "expired", "noted",
    )  # fmt: skip
    for status in statuses:
        add(database, "agent_decisions", **decision(status=status))
    for mode in ("off", "supervised", "autonomous", None):
        add(database, "agent_decisions", **decision(mode=mode))
    assert count(database, "agent_decisions") == 17
    # Fără alte valori: nicio dovadă, niciun rezultat, ore reale puse de bază.
    chosen = decision()
    add(database, "agent_decisions", **chosen)
    row = database.execute(
        "SELECT mode, evidence, outcome, created_at IS NOT NULL, updated_at IS NOT NULL "
        "FROM agent_decisions WHERE id = %s",
        (chosen["id"],),
    )
    assert row.fetchone() == (None, [], None, True, True)


def test_decision_actions_accept_only_the_listed_values(database):
    chosen = decision()
    add(database, "agent_decisions", **chosen)
    owner = chosen["id"]
    assert refused(database, "agent_decision_actions", **step(owner, autonomy="manual")) == (
        "ck_agent_decision_actions_autonomy"
    )
    assert refused(database, "agent_decision_actions", **step(owner, status="noted")) == (
        "ck_agent_decision_actions_status"
    )
    assert count(database, "agent_decision_actions") == 0

    autonomies = ("automatic", "needs_acceptance")
    statuses = (
        "proposed", "executing", "applied", "undoing", "undone", "refused", "failed", "rejected",
        "expired",
    )  # fmt: skip
    for position, autonomy in enumerate(autonomies):
        add(database, "agent_decision_actions", **step(owner, position, autonomy=autonomy))
    for position, status in enumerate(statuses, start=len(autonomies)):
        add(database, "agent_decision_actions", **step(owner, position, status=status))
    assert count(database, "agent_decision_actions") == 11
    # O decizie nu are două acțiuni pe același loc.
    with pytest.raises(psycopg.errors.UniqueViolation) as stopped:
        add(database, "agent_decision_actions", **step(owner, 0))
    assert stopped.value.diag.constraint_name == "uq_agent_decision_actions_decision_id_position"


def test_decision_actions_start_at_position_zero(database):
    chosen = decision()
    add(database, "agent_decisions", **chosen)
    assert refused(database, "agent_decision_actions", **step(chosen["id"], -1)) == (
        "ck_agent_decision_actions_position"
    )
    assert count(database, "agent_decision_actions") == 0
    add(database, "agent_decision_actions", **step(chosen["id"], 0))
    assert count(database, "agent_decision_actions") == 1


def test_policies_accept_only_short_texts_from_the_listed_sources(database):
    assert refused(database, "agent_policies", **policy(text="")) == "ck_agent_policies_text"
    assert refused(database, "agent_policies", **policy(text="ă" * 281)) == "ck_agent_policies_text"
    assert refused(database, "agent_policies", **policy(source="agent")) == "ck_agent_policies_source"
    assert count(database, "agent_policies") == 0

    # Limita este în caractere, nu în octeți: „ă” ocupă doi octeți.
    for text in ("ă", "ă" * 280):
        add(database, "agent_policies", **policy(text=text))
    for source in ("human", "chat"):
        add(database, "agent_policies", **policy(source=source))
    chosen = policy()
    add(database, "agent_policies", **chosen)
    row = database.execute(
        "SELECT source, created_at IS NOT NULL FROM agent_policies WHERE id = %s", (chosen["id"],)
    )
    assert row.fetchone() == ("human", True)
    assert count(database, "agent_policies") == 5


def test_agent_state_accepts_only_the_listed_modes(database):
    assert refused(database, "agent_state", event_id=EVENT, mode="manual") == "ck_agent_state_mode"
    assert count(database, "agent_state") == 0

    # Un rând pe eveniment: fără alte valori, agentul este oprit.
    add(database, "agent_state", event_id=EVENT)
    row = database.execute(
        "SELECT mode, paused_code, paused_message, last_decision_at, last_heartbeat_at, "
        "updated_at IS NOT NULL FROM agent_state"
    )
    assert row.fetchall() == [("off", None, None, None, None, True)]
    for mode in ("supervised", "autonomous", "off"):
        database.execute("UPDATE agent_state SET mode = %s", (mode,))
        assert database.execute("SELECT mode FROM agent_state").fetchall() == [(mode,)]
    with pytest.raises(psycopg.errors.CheckViolation):
        database.execute("UPDATE agent_state SET mode = 'manual'")
    with pytest.raises(psycopg.errors.UniqueViolation):
        add(database, "agent_state", event_id=EVENT)


def test_agent_state_pauses_with_both_a_code_and_a_message(database):
    assert refused(database, "agent_state", event_id=EVENT, paused_code="model_unavailable") == (
        "ck_agent_state_paused"
    )
    message = "Modelul nu răspunde."
    assert refused(database, "agent_state", event_id=EVENT, paused_message=message) == (
        "ck_agent_state_paused"
    )
    assert count(database, "agent_state") == 0

    add(
        database, "agent_state", event_id=EVENT, paused_code="model_unavailable",
        paused_message=message,
    )  # fmt: skip
    # Nicio schimbare nu lasă doar una dintre ele.
    with pytest.raises(psycopg.errors.CheckViolation) as stopped:
        database.execute("UPDATE agent_state SET paused_message = NULL")
    assert stopped.value.diag.constraint_name == "ck_agent_state_paused"
    database.execute("UPDATE agent_state SET paused_code = NULL, paused_message = NULL")
    row = database.execute("SELECT paused_code, paused_message FROM agent_state")
    assert row.fetchall() == [(None, None)]


def test_problems_accept_only_an_agent_severity_between_zero_and_one(database):
    for severity in (-0.01, 1.01):
        assert refused(database, "situation_problems", **problem(agent_severity=severity)) == (
            "ck_situation_problems_agent_severity"
        )
    assert count(database, "situation_problems") == 0

    for severity in (None, 0, 1):
        name = f"gate-understaffed:poarta-{severity}"
        add(database, "situation_problems", **problem(problem_id=name, agent_severity=severity))
    rows = database.execute("SELECT agent_severity FROM situation_problems")
    assert sorted(rows.fetchall(), key=lambda row: (row[0] is not None, row[0])) == [
        (None,), (0.0,), (1.0,),
    ]  # fmt: skip


def test_problems_accept_only_a_severity_between_zero_and_one(database):
    for severity in (-0.01, 1.01):
        assert refused(database, "situation_problems", **problem(severity=severity)) == (
            "ck_situation_problems_severity"
        )
    assert count(database, "situation_problems") == 0

    for severity in (0, 0.5, 1):
        name = f"gate-understaffed:poarta-{severity}"
        add(database, "situation_problems", **problem(problem_id=name, severity=severity))
    rows = database.execute(
        "SELECT severity, agent_severity, agent_decision_id FROM situation_problems ORDER BY severity"
    )
    assert rows.fetchall() == [(0.0, None, None), (0.5, None, None), (1.0, None, None)]
    # Aceeași problemă a aceluiași eveniment are un singur rând.
    with pytest.raises(psycopg.errors.UniqueViolation):
        add(database, "situation_problems", **problem(problem_id="gate-understaffed:poarta-0"))


# --- Numerele care doar cresc ---


def test_command_sequence_never_restarts(database):
    for _ in range(3):
        add(database, "simulation_commands", **command())
    rows = database.execute("SELECT sequence FROM simulation_commands")
    before = {given for (given,) in rows}
    assert len(before) == 3

    database.execute("DELETE FROM simulation_commands")
    add(database, "simulation_commands", **command())
    (after,) = database.execute("SELECT sequence FROM simulation_commands").fetchone()
    assert after > max(before)

    # Numărul îl dă doar baza: o valoare aleasă de altcineva se refuză.
    with pytest.raises(psycopg.errors.GeneratedAlways):
        add(database, "simulation_commands", **command(sequence=after + 100))
    assert count(database, "simulation_commands") == 1


def test_decision_revisions_only_grow(database):
    first, second = decision(), decision()
    add(database, "agent_decisions", **first)
    add(database, "agent_decisions", **second)
    assert revision(database, second["id"]) > revision(database, first["id"])

    # O schimbare ia următoarea valoare, peste toate cele date până atunci.
    changed = next_revision(database, first["id"])
    assert changed > revision(database, second["id"])
    assert revision(database, first["id"]) == changed
    again = next_revision(database, second["id"])
    assert again > changed

    database.execute("DELETE FROM agent_decisions")
    third = decision()
    add(database, "agent_decisions", **third)
    fresh = revision(database, third["id"])
    assert fresh > again
    assert next_revision(database, third["id"]) > fresh

    # Două decizii nu poartă același număr.
    with pytest.raises(psycopg.errors.UniqueViolation) as stopped:
        add(database, "agent_decisions", **decision(revision=revision(database, third["id"])))
    assert stopped.value.diag.constraint_name == "uq_agent_decisions_revision"


# --- Deciziile și acțiunile lor ---


def test_deleting_a_decision_deletes_its_actions(database):
    gone, kept = decision(), decision()
    for chosen in (gone, kept):
        add(database, "agent_decisions", **chosen)
        for position in range(2):
            add(database, "agent_decision_actions", **step(chosen["id"], position))
    assert count(database, "agent_decision_actions") == 4

    database.execute("DELETE FROM agent_decisions WHERE id = %s", (gone["id"],))
    left = database.execute("SELECT DISTINCT decision_id FROM agent_decision_actions").fetchall()
    assert left == [(kept["id"],)]
    assert count(database, "agent_decision_actions") == 2
    # O acțiune nu există fără decizia ei.
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        add(database, "agent_decision_actions", **step(gone["id"]))


# --- Golirea serii ---


OTHER = "alt-festival-2025"
EARLIER = "2025-07-01T12:00:00Z"  # o oră reală veche pentru `updated_at`, ca mutarea să se vadă


@pytest.fixture
def other_event(database):
    """Al doilea eveniment, o copie a celui demo, șters cu tot ce ține de el la sfârșit."""
    database.execute(
        "INSERT INTO events SELECT %s, name, timezone, starts_at, ends_at, venue_name, "
        "venue_location, approach_thresholds_m, simulated FROM events WHERE id = %s",
        (OTHER, EVENT),
    )
    yield OTHER
    database.execute("DELETE FROM agent_decisions WHERE event_id = %s", (OTHER,))
    for table in TABLES - {"agent_decisions", "agent_decision_actions"}:
        database.execute(f"DELETE FROM {table} WHERE event_id = %s", (OTHER,))
    database.execute("DELETE FROM events WHERE id = %s", (OTHER,))


def evening(database, event_id) -> tuple:
    """Câte un rând în fiecare tabel al serii pentru un eveniment; întoarce comanda și decizia."""
    add(database, "operations_snapshots", **snapshot(event_id=event_id))
    sent = command(event_id=event_id)
    add(database, "simulation_commands", **sent)
    chosen = decision(event_id=event_id)
    add(database, "agent_decisions", **chosen)
    add(database, "agent_decision_actions", **step(chosen["id"], command_id=sent["id"]))
    add(
        database, "situation_problems",
        **problem(event_id=event_id, agent_decision_id=chosen["id"], agent_severity=0.5),
    )  # fmt: skip
    return sent, chosen


def updated(database) -> dict[str, datetime]:
    return dict(database.execute("SELECT event_id, updated_at FROM agent_state").fetchall())


def test_reset_empties_the_evening_and_keeps_what_the_organiser_chose(api, database, other_event):
    # Golirea este a întregii baze, nu a unui eveniment: amândouă își pierd seara.
    sent, chosen = evening(database, EVENT)
    evening(database, other_event)
    rules = [policy(), policy(text="Anunță-mă înainte să închizi o zonă.", source="chat")]
    rules.append(policy(event_id=other_event))
    for rule in rules:
        add(database, "agent_policies", **rule)
    # Primul eveniment are o pauză și ultimele momente; al doilea nu are nimic de golit.
    add(
        database, "agent_state", event_id=EVENT, mode="supervised", paused_code="model_unavailable",
        paused_message="Modelul nu răspunde.", last_decision_at=MOMENT, last_heartbeat_at=MOMENT,
        updated_at=EARLIER,
    )  # fmt: skip
    add(database, "agent_state", event_id=other_event, mode="autonomous", updated_at=EARLIER)
    earlier = updated(database)
    (sequence,) = database.execute("SELECT max(sequence) FROM simulation_commands").fetchone()
    last = next_revision(database, chosen["id"])

    (before,) = database.execute("SELECT now()").fetchone()
    response = api.post("/v1/simulation/reset")
    assert (response.status_code, response.content) == (204, b"")
    emptied = (
        "operations_snapshots", "simulation_commands", "agent_decision_actions", "agent_decisions",
        "situation_problems",
    )  # fmt: skip
    for table in emptied:
        assert count(database, table) == 0, table
    # Regulile organizatorului și modul ales de el rămân; pauza și ultimele momente erau ale serii.
    kept = database.execute("SELECT id, event_id, text, source FROM agent_policies").fetchall()
    assert set(kept) == {
        (rule["id"], rule["event_id"], rule["text"], rule.get("source", "human")) for rule in rules
    }
    state = database.execute(
        "SELECT event_id, mode, paused_code, paused_message, last_decision_at, last_heartbeat_at "
        "FROM agent_state ORDER BY event_id"
    )
    assert state.fetchall() == [
        (other_event, "autonomous", None, None, None, None),
        (EVENT, "supervised", None, None, None, None),
    ]
    # Doar rândul care s-a schimbat primește ora reală a golirii.
    after = updated(database)
    assert after[EVENT] >= before > earlier[EVENT]
    assert after[other_event] == earlier[other_event]

    # Seara următoare continuă numărătoarea, nu o reia.
    add(database, "simulation_commands", **command())
    assert database.execute("SELECT sequence FROM simulation_commands").fetchone()[0] > sequence
    following = decision()
    add(database, "agent_decisions", **following)
    assert revision(database, following["id"]) > last
    # O a doua golire, fără nimic de golit în `agent_state`, nu atinge stările și regulile.
    assert api.post("/v1/simulation/reset").status_code == 204
    assert count(database, "agent_policies") == 3
    assert updated(database) == after
    modes = database.execute("SELECT event_id, mode FROM agent_state").fetchall()
    assert set(modes) == {(EVENT, "supervised"), (other_event, "autonomous")}


def test_reset_without_an_agent_state_adds_none(api, database):
    assert api.post("/v1/simulation/reset").status_code == 204
    assert all(count(database, table) == 0 for table in TABLES)


# --- Modelele ---


def test_the_models_write_what_the_tables_expect(database, seeded_database):
    """Ce vor face serviciile prin SQLAlchemy: identitatea, secvența și valorile JSON lipsă."""
    engine = create_engine(seeded_database)
    try:
        with engine.begin() as connection:
            sent = connection.execute(
                insert(models.SimulationCommand)
                .values(id=uuid4(), event_id=EVENT, issuer="human", action=LANES, result=None)
                .returning(models.SimulationCommand.sequence, models.SimulationCommand.status)
            ).one()
            chosen = uuid4()
            first = connection.scalar(
                insert(models.AgentDecision)
                .values(
                    id=chosen, event_id=EVENT, kind="no_action", status="noted",
                    trigger={"kind": "heartbeat"}, summary="Nimic de făcut.", reasoning="Totul merge.",
                    decided_at=datetime(2025, 7, 12, 19, tzinfo=UTC), simulated=True, outcome=None,
                )  # fmt: skip
                .returning(models.AgentDecision.revision)
            )
            changed = connection.scalar(
                update(models.AgentDecision)
                .where(models.AgentDecision.id == chosen)
                .values(revision=models.DECISION_REVISION.next_value(), status="expired")
                .returning(models.AgentDecision.revision)
            )
            connection.execute(
                insert(models.AgentDecisionAction).values(
                    id=uuid4(), decision_id=chosen, position=0, action=LANES, summary="4 culoare.",
                    autonomy="automatic", status="proposed", refusal=None,
                )  # fmt: skip
            )
            evidence = connection.scalar(select(models.AgentDecision.evidence))
            # `None` din Python ajunge NULL în bază, nu valoarea JSON `null`.
            missing = (
                connection.scalar(select(models.AgentDecision.outcome.is_(None))),
                connection.scalar(select(models.AgentDecisionAction.refusal.is_(None))),
            )
            connection.execute(delete(models.AgentDecision))
    finally:
        engine.dispose()
    assert (sent.sequence >= 1, sent.status) == (True, "pending")
    assert changed > first >= 1
    assert evidence == []
    assert missing == (True, True)
    assert database.execute("SELECT result IS NULL FROM simulation_commands").fetchall() == [(True,)]
    assert count(database, "agent_decision_actions") == 0
