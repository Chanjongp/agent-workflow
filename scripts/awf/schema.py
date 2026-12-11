"""JSON Schema 의 작은 부분집합 검증기.

지원 키워드: type · required · properties · additionalProperties(bool 또는 schema) · items ·
enum · const · pattern · minimum · maximum · minLength · minItems · uniqueItems · oneOf · $ref(#/$defs/…).
계약의 schema.json 은 이 키워드만 쓴다.
"""

from __future__ import annotations

import re

_TYPES = {
    "object": dict,
    "array": list,
    "string": str,
    "boolean": bool,
    "null": type(None),
}


def _is_type(value, name: str) -> bool:
    if name == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if name == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    return isinstance(value, _TYPES[name])


def validate(value, schema: dict, root: dict | None = None, path: str = "$") -> list[str]:
    root = root if root is not None else schema
    if "$ref" in schema:
        ref = schema["$ref"]
        if not ref.startswith("#/$defs/"):
            return [f"{path}: 지원하지 않는 $ref {ref}"]
        return validate(value, root["$defs"][ref.split("/")[-1]], root, path)
    errors: list[str] = []
    if "type" in schema:
        names = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
        if not any(_is_type(value, n) for n in names):
            return [f"{path}: 형이 {'|'.join(names)} 가 아니다"]
    if "const" in schema and value != schema["const"]:
        errors.append(f"{path}: 값은 {schema['const']!r} 이어야 한다")
    if "enum" in schema and value not in schema["enum"]:
        errors.append(f"{path}: {value!r} 는 허용 값 {schema['enum']} 밖이다")
    if isinstance(value, str):
        if "pattern" in schema and not re.search(schema["pattern"], value):
            errors.append(f"{path}: {value!r} 가 꼴 {schema['pattern']} 에 맞지 않는다")
        if len(value) < schema.get("minLength", 0):
            errors.append(f"{path}: 비어 있으면 안 된다")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            errors.append(f"{path}: {schema['minimum']} 이상이어야 한다")
        if "maximum" in schema and value > schema["maximum"]:
            errors.append(f"{path}: {schema['maximum']} 이하여야 한다")
    if isinstance(value, dict):
        for key in schema.get("required", []):
            if key not in value:
                errors.append(f"{path}: 필수 키 {key} 가 없다")
        props = schema.get("properties", {})
        extra = schema.get("additionalProperties", True)
        for key, sub in value.items():
            if key in props:
                errors += validate(sub, props[key], root, f"{path}.{key}")
            elif extra is False:
                errors.append(f"{path}: 모르는 키 {key}")
            elif isinstance(extra, dict):
                errors += validate(sub, extra, root, f"{path}.{key}")
    if isinstance(value, list):
        if len(value) < schema.get("minItems", 0):
            errors.append(f"{path}: 항목이 {schema['minItems']} 개 이상이어야 한다")
        if schema.get("uniqueItems") and len({repr(v) for v in value}) != len(value):
            errors.append(f"{path}: 항목이 겹친다")
        if "items" in schema:
            for i, item in enumerate(value):
                errors += validate(item, schema["items"], root, f"{path}[{i}]")
    if "oneOf" in schema:
        passing = [s for s in schema["oneOf"] if not validate(value, s, root, path)]
        if len(passing) != 1:
            errors.append(f"{path}: oneOf 중 정확히 하나에 맞아야 한다({len(passing)}개 맞음)")
    return errors
