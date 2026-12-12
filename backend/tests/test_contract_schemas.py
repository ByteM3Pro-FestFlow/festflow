"""Modelele C1 din `schemas.py` sunt schemele din `contracts/openapi.yaml`, una câte una.

Nu au încă rute, deci `test_contract.py` nu le vede: aici se compară direct schema JSON a
fiecărui model cu componenta lui din contract, cu aceeași normalizare. Nu cer bază de date.
"""

import copy
import json
from pathlib import Path

import pytest
from pydantic import TypeAdapter, ValidationError

from festflow import schemas
from tests.conftest import REPO
from tests.test_contract import CONTRACT, normalize

# Componentele adăugate de contractul C1 (tabloul operațional, comenzile, agentul).
C1 = [
    "PathId", "PlaceId", "PlaceKind", "PlaceRef", "Place", "StaffRole", "OperationsUpdate",
    "DispatcherSettings", "GateOperations", "PostStaffing", "PostStaffByRole", "IncidentKind",
    "IncidentState", "Incident", "StaffPool", "StandOperations", "OperationsScore", "ScoreNow",
    "ScoreTotals", "ScoreBaselines", "Operations", "OperationsUpdated", "Action",
    "MoveStaffAction", "ReleaseStaffAction", "SetGateLanesAction", "SetGateOpenAction",
    "SetStandServersAction", "SetStandOpenAction", "SetZoneClosedAction", "SetPathClosedAction",
    "NotifyVisitorsAction", "SetDispatcherAction", "CommandIssuer", "CommandStatus",
    "SimulationCommand", "SimulationCommandList", "CommandResult", "AppliedResult",
    "RefusedResult", "Refusal", "CommandEffect", "NotifiedCount", "GateStaffing",
    "GateStaffingRow", "ProblemKind", "Situation", "Problem", "Evidence", "EvidenceSource",
    "AgentMode", "AgentModeUpdate", "AgentState", "ActionAutonomy", "ActionStatus",
    "DecisionStatus", "DecisionKind", "Decision", "DecisionTrigger", "DecisionAction",
    "RefusalBy", "DecisionOutcome", "OutcomeFigure", "DecisionList", "Policy", "PolicyCreate",
    "PolicyList", "ChatRequest", "ChatMessage", "ChatDelta", "ChatPolicyProposal", "ChatDone",
    "ChatError",
]

EXAMPLES = REPO / "contracts/examples"
# Dosarul de exemple și componenta după care se citesc.
FOLDERS = {
    "operations": "OperationsUpdate",
    "commands": "SimulationCommand",
    "command-results": "CommandResult",
}


def adapter(name: str) -> TypeAdapter:
    return TypeAdapter(getattr(schemas, name))


def exported(name: str, mode: str) -> dict:
    """Schema JSON a modelului, normalizată ca în `test_contract.py`."""
    schema = adapter(name).json_schema(mode=mode, ref_template="#/$defs/{model}")
    definitions = schema.pop("$defs", {})
    return normalize(schema, {"$defs": definitions})


def in_contract(name: str, spec: dict = CONTRACT) -> dict:
    return normalize(spec["components"]["schemas"][name], spec)


def examples(folder: str) -> list[Path]:
    return sorted((EXAMPLES / folder).glob("*.json"))


def read(path: Path):
    return json.loads(path.read_text())


# --- 1. Fiecare model este componenta lui din contract ---


def test_every_c1_component_is_in_the_contract():
    missing = [name for name in C1 if name not in CONTRACT["components"]["schemas"]]
    assert missing == []


@pytest.mark.parametrize("mode", ["validation", "serialization"])
@pytest.mark.parametrize("name", C1)
def test_model_matches_its_contract_component(name, mode):
    assert exported(name, mode) == in_contract(name)


# --- 2. Comparația vede o diferență reală ---


def _drop_required(spec):
    spec["components"]["schemas"]["OperationsUpdate"]["required"].remove("run_id")


def _raise_maximum(spec):
    spec["components"]["schemas"]["StandOperations"]["properties"]["servers"]["maximum"] = 41


def _allow_extra(spec):
    del spec["components"]["schemas"]["Refusal"]["additionalProperties"]


def _drop_variant(spec):
    spec["components"]["schemas"]["Action"]["oneOf"].pop()


def _change_nested_pattern(spec):
    # Schimbarea stă într-o componentă la care `OperationsUpdate` ajunge doar prin referințe.
    spec["components"]["schemas"]["PathId"]["maxLength"] = 131


@pytest.mark.parametrize(
    "name, mutate",
    [
        ("OperationsUpdate", _drop_required),
        ("StandOperations", _raise_maximum),
        ("Refusal", _allow_extra),
        ("Action", _drop_variant),
        ("OperationsUpdate", _change_nested_pattern),
    ],
)
def test_comparison_reports_a_changed_contract(name, mutate):
    spec = copy.deepcopy(CONTRACT)
    mutate(spec)
    assert in_contract(name, spec) != in_contract(name)
    assert exported(name, "validation") != in_contract(name, spec)


# --- 3. Exemplele valide trec, cele invalide sunt respinse ---


VALID = [(folder, path) for folder in FOLDERS for path in examples(folder)]
INVALID = [(folder, path) for folder in FOLDERS for path in examples(f"invalid/{folder}")]


def test_there_are_examples_in_every_folder():
    for folder in FOLDERS:
        assert examples(folder), folder
        assert examples(f"invalid/{folder}"), folder


@pytest.mark.parametrize("folder, path", VALID, ids=lambda value: getattr(value, "name", value))
def test_valid_example_parses(folder, path):
    adapter(FOLDERS[folder]).validate_python(read(path))


@pytest.mark.parametrize("folder, path", INVALID, ids=lambda value: getattr(value, "name", value))
def test_invalid_example_is_rejected(folder, path):
    with pytest.raises(ValidationError):
        adapter(FOLDERS[folder]).validate_python(read(path))


# --- 4. Un exemplu citit și scris înapoi rămâne neschimbat ---


@pytest.mark.parametrize("folder, path", VALID, ids=lambda value: getattr(value, "name", value))
def test_valid_example_serialises_back_unchanged(folder, path):
    example = read(path)
    parsed = adapter(FOLDERS[folder]).validate_python(example)
    assert parsed.model_dump(mode="json", exclude_none=True) == example


def test_absent_is_not_null():
    picture = read(EXAMPLES / "operations/empty-start.json")
    picture["stands"] = None
    with pytest.raises(ValidationError):
        schemas.OperationsUpdate.model_validate(picture)


# --- 5. Uniunile cu discriminator ---


REFUSAL = {"code": "conflict", "message": "Poarta este blocată."}


@pytest.mark.parametrize(
    "result",
    [
        {"status": "refused", "applied_at": "2025-07-12T18:30:40Z"},
        {
            "status": "refused",
            "applied_at": "2025-07-12T18:30:40Z",
            "reason": REFUSAL,
            "effect": {"staff_moved": 1},
        },
        {"status": "applied", "applied_at": "2025-07-12T18:30:40Z", "reason": REFUSAL},
        {"applied_at": "2025-07-12T18:30:40Z"},
    ],
    ids=["refused-without-reason", "refused-with-effect", "applied-with-reason", "no-status"],
)
def test_command_result_rejects_the_wrong_shape(result):
    with pytest.raises(ValidationError):
        adapter("CommandResult").validate_python(result)


@pytest.mark.parametrize(
    "result, model",
    [
        ({"status": "applied", "applied_at": "2025-07-12T18:30:40Z"}, "AppliedResult"),
        ({"status": "refused", "applied_at": "2025-07-12T18:30:40Z", "reason": REFUSAL}, "RefusedResult"),
    ],
)
def test_command_result_picks_its_shape_by_status(result, model):
    assert type(adapter("CommandResult").validate_python(result)) is getattr(schemas, model)


GATE = {"kind": "gate", "id": "poarta-vest"}
ACTIONS = {
    "MoveStaffAction": {"kind": "move_staff", "role": "gate", "count": 2, "to": GATE},
    "ReleaseStaffAction": {"kind": "release_staff", "command_id": "4e2a7b90-1c3d-4e5f-a6b7-c8d9e0f1a2b3"},
    "SetGateLanesAction": {"kind": "set_gate_lanes", "gate_id": "poarta-vest", "lanes": 4},
    "SetGateOpenAction": {"kind": "set_gate_open", "gate_id": "poarta-vest", "open": False},
    "SetStandServersAction": {"kind": "set_stand_servers", "poi_id": "cafenea-tanz", "servers": 4},
    "SetStandOpenAction": {"kind": "set_stand_open", "poi_id": "cafenea-tanz", "open": True},
    "SetZoneClosedAction": {"kind": "set_zone_closed", "zone_id": "arena", "closed": True},
    "SetPathClosedAction": {"kind": "set_path_closed", "path_id": "j-sud--j-arena", "closed": True},
    "NotifyVisitorsAction": {"kind": "notify_visitors", "target": GATE, "message": "Mergeți la Est."},
    "SetDispatcherAction": {"kind": "set_dispatcher", "enabled": False},
}


@pytest.mark.parametrize("model, action", ACTIONS.items())
def test_action_picks_its_shape_by_kind(model, action):
    parsed = adapter("Action").validate_python(action)
    assert type(parsed) is getattr(schemas, model)
    assert parsed.model_dump(mode="json", exclude_none=True) == action


def test_move_staff_keeps_the_name_from():
    action = {**ACTIONS["MoveStaffAction"], "from": {"kind": "gate", "id": "poarta-arena"}}
    parsed = adapter("Action").validate_python(action)
    assert parsed.model_dump(mode="json", exclude_none=True) == action
    with pytest.raises(ValidationError):
        adapter("Action").validate_python({**ACTIONS["MoveStaffAction"], "from_": GATE})


@pytest.mark.parametrize(
    "action",
    [
        {"kind": "teleport_staff", "role": "gate", "count": 2, "to": GATE},
        {"role": "gate", "count": 2, "to": GATE},
        {"kind": "set_gate_open", "gate_id": "poarta-vest", "lanes": 4},
        {"kind": "set_gate_lanes", "gate_id": "poarta-vest", "open": False},
        {"kind": "move_staff", "gate_id": "poarta-vest", "lanes": 4},
        {"kind": "set_zone_closed", "path_id": "j-sud--j-arena", "closed": True},
        {"kind": "set_dispatcher", "enabled": False, "gate_id": "poarta-vest"},
    ],
    ids=[
        "unknown-kind",
        "no-kind",
        "gate-open-with-lanes",
        "gate-lanes-with-open",
        "move-staff-with-lanes",
        "zone-closed-with-path",
        "dispatcher-with-gate",
    ],
)
def test_action_rejects_the_wrong_shape(action):
    with pytest.raises(ValidationError):
        adapter("Action").validate_python(action)


# --- Câteva reguli din contract pe care schema le spune doar prin tip ---


@pytest.mark.parametrize(
    "value",
    ["2", 2.0, True],
    ids=["text", "fraction", "boolean"],
)
def test_simulator_integers_are_strict(value):
    with pytest.raises(ValidationError):
        schemas.SetGateLanesAction.model_validate(
            {"kind": "set_gate_lanes", "gate_id": "poarta-vest", "lanes": value}
        )


def test_simulator_booleans_are_strict():
    with pytest.raises(ValidationError):
        schemas.SetGateOpenAction.model_validate(
            {"kind": "set_gate_open", "gate_id": "poarta-vest", "open": "false"}
        )


def test_unique_lists_refuse_repeats():
    picture = read(EXAMPLES / "operations/empty-start.json")
    picture["closed_zone_ids"] = ["arena", "arena"]
    with pytest.raises(ValidationError):
        schemas.OperationsUpdate.model_validate(picture)
