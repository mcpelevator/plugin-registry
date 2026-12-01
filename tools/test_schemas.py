"""Exercise published schemas as an independent registry client using Draft 2020-12."""

import json
from pathlib import Path

from jsonschema import Draft202012Validator

root = Path("schema/v1")


def load(path):
    return json.loads(path.read_bytes())


def validator(name):
    schema = load(root / (name + ".json"))
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


publisher = validator("publisher")
assert publisher.is_valid(load(root / "fixtures/valid-publisher.json"))
for path in ("invalid-publisher.json", "invalid-package-key.json"):
    assert not publisher.is_valid(load(root / "fixtures" / path)), path

index = validator("index")
assert index.is_valid(load(root / "fixtures/valid-index.json"))
assert not index.is_valid(load(root / "fixtures/invalid-index.json"))
record = load(root / "fixtures/valid-release.json")
release = validator("release")
assert release.is_valid(record)
assert index.is_valid({"schema_version": 1, "entries": [record]})
for dependencies in ({"unqualified": "1.0.0"}, {"ok/name": 100}, {"../escape": {}}):
    candidate = {**record, "dependencies": dependencies}
    assert not release.is_valid(candidate), dependencies
    assert not index.is_valid({"schema_version": 1, "entries": [candidate]}), dependencies
print("Validated publisher, release and embedded index mapping constraints")
