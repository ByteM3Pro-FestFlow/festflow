"""Specificația exportată din cod este cea din `contracts/openapi.yaml`."""

import pytest
import yaml

from festflow.main import app
from tests.conftest import REPO

CONTRACT = yaml.safe_load((REPO / "contracts/openapi.yaml").read_text())
EXPORTED = app.openapi()

# Texte și detalii de generator, care nu schimbă ce se trimite pe rețea.
IGNORED = {"description", "title", "summary", "example", "examples", "discriminator"}


def normalize(node, spec, *, is_properties=False):
    """Desface referințele și aduce cele două feluri de a scrie aceeași schemă la unul singur."""
    if isinstance(node, list):
        return [normalize(item, spec) for item in node]
    if not isinstance(node, dict):
        return node
    if "$ref" in node:
        target = spec
        for part in node["$ref"].removeprefix("#/").split("/"):
            target = target[part]
        node = target
    result = {
        key: normalize(value, spec, is_properties=key == "properties" and not is_properties)
        for key, value in node.items()
        if is_properties or key not in IGNORED
    }
    if is_properties:
        return result
    if "const" in result:
        result["enum"] = [result.pop("const")]
    if "required" in result and isinstance(result["required"], list):
        result["required"] = sorted(result["required"])
    return result


def operation(spec, path, method):
    node = spec["paths"][path][method]
    parameters = [normalize(parameter, spec) for parameter in node.get("parameters", [])]
    return {
        "operationId": node["operationId"],
        "tags": node["tags"],
        "parameters": {
            parameter["name"]: (parameter["in"], parameter.get("required", False), parameter["schema"])
            for parameter in parameters
        },
        "requestBody": normalize(node.get("requestBody"), spec),
        "responses": normalize(node["responses"], spec),
    }


@pytest.mark.parametrize(
    "path, method", [(path, method) for path, methods in EXPORTED["paths"].items() for method in methods]
)
def test_operation_matches_the_contract(path, method):
    assert operation(EXPORTED, path, method) == operation(CONTRACT, path, method)


def test_security_matches_the_contract():
    scheme = EXPORTED["components"]["securitySchemes"]["bearerAuth"]
    assert (scheme["type"], scheme["scheme"]) == ("http", "bearer")
    for methods in EXPORTED["paths"].values():
        assert all(node["security"] == CONTRACT["security"] for node in methods.values())
