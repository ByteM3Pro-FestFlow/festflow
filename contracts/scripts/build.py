"""Generează și verifică fișierele derivate din `openapi.yaml`.

    uv run scripts/build.py           # regenerează schemas/ și mcp/tools.json
    uv run scripts/build.py --check   # verifică tot, fără să scrie nimic

Verificări: documentul OpenAPI este valid, fișierele generate sunt la zi, exemplele
din `openapi.yaml` și din `examples/` respectă schemele, iar exemplele din
`examples/invalid/` sunt respinse.
"""
# /// script
# requires-python = ">=3.11"
# dependencies = ["pyyaml>=6", "jsonschema>=4.21", "openapi-spec-validator>=0.7"]
# ///

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import yaml
from jsonschema import Draft202012Validator, FormatChecker
from openapi_spec_validator import validate as validate_openapi

ROOT = Path(__file__).resolve().parent.parent
REF_PREFIX = "#/components/schemas/"
SCHEMA_ID = "https://festflow.andreinita.com/contracts/v1/"
DIALECT = "https://json-schema.org/draft/2020-12/schema"


class Loader(yaml.SafeLoader):
    """Ca SafeLoader, dar lasă datele și orele ca text."""


Loader.yaml_implicit_resolvers = {
    key: [(tag, regexp) for tag, regexp in resolvers if tag != "tag:yaml.org,2002:timestamp"]
    for key, resolvers in yaml.SafeLoader.yaml_implicit_resolvers.items()
}


def load_yaml(path: Path):
    return yaml.load(path.read_text(encoding="utf-8"), Loader=Loader)


def walk(node, visit):
    if isinstance(node, dict):
        visit(node)
        for value in node.values():
            walk(value, visit)
    elif isinstance(node, list):
        for value in node:
            walk(value, visit)


def referenced(node) -> set[str]:
    names: set[str] = set()

    def visit(obj):
        ref = obj.get("$ref")
        if isinstance(ref, str) and ref.startswith(REF_PREFIX):
            names.add(ref[len(REF_PREFIX):])

    walk(node, visit)
    return names


def standalone(schema: dict, components: dict) -> dict:
    """Schema cu tot ce referă, mutat în `$defs`, fără cuvintele-cheie OpenAPI."""
    defs: dict[str, dict] = {}
    pending = sorted(referenced(schema))
    while pending:
        name = pending.pop()
        if name in defs:
            continue
        defs[name] = copy.deepcopy(components[name])
        pending.extend(sorted(referenced(defs[name]) - defs.keys()))

    out = copy.deepcopy(schema)
    if defs:
        out["$defs"] = {name: defs[name] for name in sorted(defs)}

    def visit(obj):
        ref = obj.get("$ref")
        if isinstance(ref, str) and ref.startswith(REF_PREFIX):
            obj["$ref"] = "#/$defs/" + ref[len(REF_PREFIX):]
        obj.pop("discriminator", None)
        if "example" in obj and not isinstance(obj.get("properties"), dict):
            obj.pop("example", None)

    walk(out, visit)
    return out


def schema_file(name: str, filename: str, components: dict) -> dict:
    body = standalone({"$ref": REF_PREFIX + name}, components)
    root = body["$defs"].pop(name)
    return {"$schema": DIALECT, "$id": SCHEMA_ID + filename, "title": name, **root, "$defs": body["$defs"]}


def mcp_tools(source: list[dict], components: dict) -> dict:
    tools = []
    for tool in source:
        properties = {
            "event_id": {
                "$ref": REF_PREFIX + "Slug",
                "description": "Evenimentul. Fără el, evenimentul demo.",
            },
            **tool["input"],
        }
        shape = {"type": "object", "properties": properties, "additionalProperties": False}
        if tool.get("required"):
            shape["required"] = tool["required"]
        input_schema = standalone(shape, components)
        output = standalone({"$ref": REF_PREFIX + tool["output"]}, components)
        output_schema = {**output["$defs"].pop(tool["output"]), "$defs": output["$defs"]}
        if not output_schema["$defs"]:
            del output_schema["$defs"]
        tools.append(
            {
                "name": tool["name"],
                "title": tool["title"],
                "description": tool["description"],
                "inputSchema": input_schema,
                "outputSchema": output_schema,
                "annotations": {"readOnlyHint": True, "idempotentHint": True, "openWorldHint": False},
                "_meta": {"festflow/rest": tool["rest"], "festflow/output": tool["output"]},
            }
        )
    return {
        "$comment": "Generat de scripts/build.py din openapi.yaml și mcp/tools.src.yaml. Nu edita de mână.",
        "tools": tools,
    }


def dump(data) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2) + "\n"


def validator(schema: dict) -> Draft202012Validator:
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema, format_checker=FormatChecker())


def errors_of(v: Draft202012Validator, instance) -> list[str]:
    return [f"{'/'.join(map(str, e.absolute_path)) or '.'}: {e.message}" for e in v.iter_errors(instance)]


def main() -> int:
    check = "--check" in sys.argv[1:]
    doc = load_yaml(ROOT / "openapi.yaml")
    components = doc["components"]["schemas"]
    problems: list[str] = []
    counted = {"exemple OpenAPI": 0, "exemple valide": 0, "exemple invalide respinse": 0}

    validate_openapi(doc)

    generated = {
        "schemas/location-event.schema.json": schema_file("LocationEvent", "location-event.schema.json", components),
        "schemas/sensor-reading.schema.json": schema_file("SensorReading", "sensor-reading.schema.json", components),
        "schemas/queue-reading.schema.json": schema_file("QueueReading", "queue-reading.schema.json", components),
        "schemas/operations-update.schema.json": schema_file(
            "OperationsUpdate", "operations-update.schema.json", components
        ),
        "schemas/simulation-command.schema.json": schema_file(
            "SimulationCommand", "simulation-command.schema.json", components
        ),
        "schemas/command-result.schema.json": schema_file("CommandResult", "command-result.schema.json", components),
        "mcp/tools.json": mcp_tools(load_yaml(ROOT / "mcp/tools.src.yaml"), components),
    }
    for rel, data in generated.items():
        path = ROOT / rel
        text = dump(data)
        if check:
            if not path.exists() or path.read_text(encoding="utf-8") != text:
                problems.append(f"{rel} nu este la zi; rulează `uv run scripts/build.py`")
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")

    # Fiecare schemă generată trebuie să fie ea însăși o schemă validă.
    for rel in generated:
        if rel.startswith("schemas/"):
            validator(generated[rel])
    for tool in generated["mcp/tools.json"]["tools"]:
        validator(tool["inputSchema"])
        validator(tool["outputSchema"])

    # Exemplele din openapi.yaml, față de schema de lângă ele.
    def check_media(where: str, media: dict):
        if "example" not in media or "schema" not in media:
            return
        v = validator({**media["schema"], "components": doc["components"]})
        counted["exemple OpenAPI"] += 1
        problems.extend(f"{where}: {e}" for e in errors_of(v, media["example"]))

    operations_seen = set()
    for route, item in doc["paths"].items():
        for method, op in item.items():
            if method not in {"get", "put", "post", "delete", "patch"}:
                continue
            if op["operationId"] in operations_seen:
                problems.append(f"operationId repetat: {op['operationId']}")
            operations_seen.add(op["operationId"])
            for media in op.get("requestBody", {}).get("content", {}).values():
                check_media(f"{method.upper()} {route} (cerere)", media)
            for status, response in op["responses"].items():
                for media in response.get("content", {}).values():
                    check_media(f"{method.upper()} {route} ({status})", media)

    # Fiecare unealtă MCP întoarce exact schema endpoint-ului ei.
    for tool in generated["mcp/tools.json"]["tools"]:
        method, route = tool["_meta"]["festflow/rest"].split(" ", 1)
        op = doc["paths"].get(route, {}).get(method.lower())
        if op is None:
            problems.append(f"{tool['name']}: endpoint-ul {method} {route} nu există")
            continue
        ref = op["responses"]["200"]["content"]["application/json"]["schema"].get("$ref", "")
        if ref != REF_PREFIX + tool["_meta"]["festflow/output"]:
            problems.append(f"{tool['name']}: schema de ieșire diferă de răspunsul {method} {route}")
        allowed = {p["name"] for p in (
            doc["components"]["parameters"][p["$ref"].rsplit("/", 1)[1]] if "$ref" in p else p
            for p in op.get("parameters", [])
        )}
        extra = set(tool["inputSchema"]["properties"]) - allowed
        if extra:
            problems.append(f"{tool['name']}: parametri fără corespondent în REST: {sorted(extra)}")
        example = op["responses"]["200"]["content"]["application/json"].get("example")
        if example is not None:
            problems.extend(
                f"{tool['name']} (exemplul REST față de outputSchema): {e}"
                for e in errors_of(validator(tool["outputSchema"]), example)
            )

    # Exemplele din examples/.
    suites = {
        "location-events": (generated["schemas/location-event.schema.json"], "LocationEventBatch"),
        "sensor-readings": (generated["schemas/sensor-reading.schema.json"], "SensorReadingBatch"),
        "queue-readings": (generated["schemas/queue-reading.schema.json"], "QueueReadingBatch"),
        # Fără loturi: fiecare fișier este un singur obiect.
        "operations": (generated["schemas/operations-update.schema.json"], None),
        "commands": (generated["schemas/simulation-command.schema.json"], None),
        "command-results": (generated["schemas/command-result.schema.json"], None),
    }
    for folder, (single, batch_name) in suites.items():
        single_v = validator(single)
        batch_v = validator(standalone({"$ref": REF_PREFIX + batch_name}, components)) if batch_name else single_v
        for path in sorted((ROOT / "examples" / folder).glob("*.json")):
            instance = json.loads(path.read_text(encoding="utf-8"))
            v = batch_v if path.name.startswith("batch") else single_v
            counted["exemple valide"] += 1
            problems.extend(f"{path.relative_to(ROOT)}: {e}" for e in errors_of(v, instance))
        for path in sorted((ROOT / "examples" / "invalid" / folder).glob("*.json")):
            instance = json.loads(path.read_text(encoding="utf-8"))
            counted["exemple invalide respinse"] += 1
            if not errors_of(single_v, instance):
                problems.append(f"{path.relative_to(ROOT)}: ar trebui respins, dar trece")

    for name, n in counted.items():
        if n == 0:
            problems.append(f"nu s-a verificat niciun element din categoria: {name}")

    if problems:
        print("\n".join(problems), file=sys.stderr)
        return 1
    summary = ", ".join(f"{n} {name}" for name, n in counted.items())
    print(f"OK: {len(operations_seen)} operații, {len(components)} scheme, "
          f"{len(generated['mcp/tools.json']['tools'])} unelte MCP, {summary}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
