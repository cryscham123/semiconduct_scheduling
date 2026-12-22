"""Validate a project's domain vocabulary and build a read-only dependency graph."""
import json
import math
import re
from datetime import date
from pathlib import Path
from typing import NamedTuple

FOLDERS = {"S": "sources", "K": "knowledge"}
ID = r"[SK]-[0-9]{3,}"
NAME = r"[a-zA-Z][a-zA-Z0-9_]*"
LINK = re.compile(rf"\[({ID})\]\(([^)]+)\)")
RULES = {"contradicts": {"SK", "KK"}, "supersedes": {"SS", "KK"},
         "invalidates": {"SK", "KK"}, "derived_from": {"KK"}}
LABELS = {"supports": "뒷받침", "justifies": "판단 근거", "contradicts": "반박",
          "supersedes": "대체", "invalidates": "무효화", "derived_from": "도출 근거"}
CITATIONS = {"supports", "justifies", "derived_from"}


class Edge(NamedTuple):
    source: str
    kind: str
    target: str


def require(condition, message):
    if not condition:
        raise ValueError(message)


def unique(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, f"중복 JSON 키 {key}")
        result[key] = value
    return result


def parse(body):
    return json.loads(body, object_pairs_hook=unique)


def section(text, heading):
    pattern = rf"^## {re.escape(heading)}[ \t]*\r?\n(.*?)(?=^## |\Z)"
    matches = re.findall(pattern, text, re.M | re.S)
    require(len(matches) < 2, f"중복 항목 {heading}")
    return matches[0].strip() if matches else ""


def string(value):
    return isinstance(value, str) and bool(value.strip())


def strings(value):
    return (isinstance(value, list) and all(map(string, value))
            and len(value) == len(set(value)))


def number(value):
    return type(value) in (int, float) and math.isfinite(value)


def validate_schema(schema):
    require(isinstance(schema, dict) and set(schema) == {"types", "relations"}
            and isinstance(schema["types"], dict) and isinstance(schema["relations"], dict),
            "ontology.json 구조 확인")
    types = schema["types"]
    for kind, fields in types.items():
        require(re.fullmatch(NAME, kind) and isinstance(fields, dict) and fields, f"유형 {kind}")
        for name, spec in fields.items():
            msg = f"속성 정의 {kind}.{name}"
            require(re.fullmatch(NAME, name) and isinstance(spec, dict)
                    and spec.get("type") in ("integer", "number", "boolean", "string", "strings")
                    and set(spec) <= {"type", "unit", "min", "exclusiveMin", "max"}, msg)
            if len(spec) > 1:
                require(spec["type"] in ("integer", "number") and string(spec.get("unit", "1")), msg)
                require(all(number(spec[k]) for k in ("min", "exclusiveMin", "max") if k in spec)
                        and not ("min" in spec and "exclusiveMin" in spec)
                        and spec.get("min", -math.inf) <= spec.get("max", math.inf)
                        and spec.get("exclusiveMin", -math.inf) < spec.get("max", math.inf), msg)
    for name, rule in schema["relations"].items():
        require(re.fullmatch(NAME, name) and name not in LABELS and isinstance(rule, dict)
                and set(rule) == {"from", "to", "required"} and type(rule["required"]) is bool
                and all(string(rule[k]) and rule[k] in types for k in ("from", "to")),
                f"관계 정의 {name}")


def validate_entity(key, data, schema):
    required = {"id", "type", "scope", "asOf", "properties", "evidence", "confidence", "relations"}
    require(isinstance(data, dict) and set(data) == required and data["id"] == key,
            f"{key} 필수 항목 또는 ID 확인")
    kind = data["type"]
    require(string(kind) and kind in schema["types"], f"{key} 미등록 유형")
    require(string(data["scope"]) and string(data["confidence"]), f"{key} 적용 범위와 확신 근거 확인")
    require(string(data["asOf"]) and date.fromisoformat(data["asOf"]).isoformat() == data["asOf"],
            f"{key} 기준일 확인")
    fields, values = schema["types"][kind], data["properties"]
    require(isinstance(values, dict) and fields.keys() == values.keys(), f"{key} 속성 목록 확인")
    for name, spec in fields.items():
        value = values[name]
        valid = {"integer": lambda v: type(v) is int, "number": number,
                 "boolean": lambda v: type(v) is bool, "string": string, "strings": strings}
        require(valid[spec["type"]](value), f"{key}.{name} 자료형 확인")
        if spec["type"] in ("integer", "number"):
            require(spec.get("min", -math.inf) <= value <= spec.get("max", math.inf)
                    and spec.get("exclusiveMin", -math.inf) < value, f"{key}.{name} 범위 확인")
    require(strings(data["evidence"]) and data["evidence"] and
            all(re.fullmatch(r"S-[0-9]{3,}", ref) for ref in data["evidence"]), f"{key} 출처 확인")
    refs = data["relations"]
    require(isinstance(refs, dict) and all(strings(v) and v for v in refs.values()), f"{key} 관계 확인")
    for name, rule in schema["relations"].items():
        if rule["from"] == kind and rule["required"]:
            require(name in refs, f"{key} 필수 관계 {name} 누락")


def source_edges(key, body, *, historical=False):
    for line in section(body, "관계").splitlines():
        if not line.strip():
            continue
        match = re.fullmatch(rf"- (\w+) {LINK.pattern}(?:\s+.*)?", line)
        if not match or len(LINK.findall(line)) != 1:
            raise ValueError(f"{key} 관계 형식 확인")
        kind, ref, url = match.groups()
        expected = f"{ref}.md" if ref.startswith("S-") else f"../knowledge/{ref}.json"
        require(url == expected or (historical and url == expected.removesuffix(".json") + ".md"),
                f"{key} 잘못된 링크 {ref}")
        yield Edge(key, kind, ref)


def check_cycles(keys, edges):
    for kind in ("supersedes", "derived_from"):
        links: dict[str, set[str]] = {key: set() for key in keys}
        for source, label, target in edges:
            if label == kind:
                links[source].add(target)
        while links:
            leaves = {key for key, refs in links.items() if not refs}
            require(leaves, f"{kind} 순환 관계 확인")
            links = {key: refs - leaves for key, refs in links.items() if key not in leaves}


def records(root: Path, candidate=None):
    schema_file = root / "ontology.json"
    require(not schema_file.is_symlink(), "스키마 경로 확인")
    schema = parse(schema_file.read_text(encoding="utf-8"))
    validate_schema(schema)
    docs = {}
    for prefix, folder in FOLDERS.items():
        directory = root / folder
        require(not directory.is_symlink(), f"{folder} 경로 확인")
        inputs = [(p, None) for p in directory.iterdir() if p.name != ".gitkeep"]
        if candidate and candidate[0].parent == directory:
            inputs.append(candidate)
        ext = ".md" if prefix == "S" else ".json"
        for path, draft in inputs:
            key = path.stem
            require(not path.is_symlink() and path.suffix == ext and key not in docs
                    and re.fullmatch(prefix + r"-[0-9]{3,}", key), f"파일 위치 또는 중복 ID 확인 {path.name}")
            body = draft if draft is not None else path.read_text(encoding="utf-8")
            if prefix == "K":
                docs[key] = parse(body)
                validate_entity(key, docs[key], schema)
            else:
                docs[key] = body
    edges: set[Edge] = set()
    for key, doc in docs.items():
        if isinstance(doc, str):
            require(re.search(r"^# \S", doc, re.M), f"{key} 제목 누락")
            for heading in ("원문", "출처 평가"):
                require(section(doc, heading), f"{key} {heading} 누락")
            refs = list(source_edges(key, doc))
        else:
            refs = [Edge(key, name, ref) for name, values in doc["relations"].items() for ref in values]
            for source in doc["evidence"]:
                require(source in docs, f"{key} 존재하지 않는 근거 {source}")
                edges.add(Edge(source, "supports", key))
        for edge in refs:
            target = edge.target
            require(target in docs, f"{key} 존재하지 않는 근거 {target}")
            rule = schema["relations"].get(edge.kind)
            allowed = key[0] + target[0] in RULES.get(edge.kind, set())
            if rule and key.startswith("K") and target.startswith("K"):
                allowed = doc["type"] == rule["from"] and docs[target]["type"] == rule["to"]
            if edge.kind == "supersedes" and key.startswith("K") and target.startswith("K"):
                allowed = doc["type"] == docs[target]["type"]
            require(allowed and key != target and edge not in edges, f"허용되지 않는 관계 {edge}")
            edges.add(edge)
    check_cycles(docs, edges)
    return docs, edges


def dependencies(docs, edges, *, citations_only=False):
    # A property change reaches its parent. Sibling properties remain independent.
    graph: dict[str, set[str]] = {key: set() for key in docs}
    fields = {key: {f"{key}.{name}" for name in doc["properties"]} if isinstance(doc, dict)
              else set() for key, doc in docs.items()}
    for key, names in fields.items():
        graph[key].update(names)
        for name in names:
            graph[name] = set()
    for source, kind, target in edges:
        if citations_only and kind not in CITATIONS:
            continue
        if kind not in LABELS:
            graph[source].add(target)
            continue
        if kind == "derived_from":
            source, target = target, source
        graph[target].add(source)
        for name in fields[target]:
            graph[name].add(source)
        if kind == "contradicts" and source.startswith("K"):
            graph[source].add(target)
            for name in fields[source]:
                graph[name].add(target)
    return graph
