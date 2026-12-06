"""Rule checks on one answer: the same rules, in Python here and in JavaScript (sdk/js/src/rules.js).

A task can be judged by rules the person sets once in the dashboard. The package runs them on the answer text it already holds in
memory and sends only `{passed, reasons}`; the text is not part of the result. Reasons are short stable codes, never content:
`empty`, `not_json`, `not_object`, `missing_key:a`, `schema_type:a.b`, `regex_no_match`, `too_long`, `forbidden:0`, `cut_off`, ...

Rules (all must hold; the list is AND-ed):
  {"type":"non_empty"}                         not blank
  {"type":"json_valid"}                        the answer is JSON (a code fence or prose around one object is tolerated)
  {"type":"json_schema","schema":{...}}        JSON that fits a safe JSON Schema subset: type, required, properties, enum,
                                               minLength, maxLength, items
  {"type":"required_keys","keys":["a","b"]}    a JSON object with these keys
  {"type":"regex","pattern":"..","must":"match"|"not_match"}   at most 200 characters, no lookbehind or backreferences, run on
                                               the first 20 000 characters only
  {"type":"length","min":1,"max":2000}         characters (Unicode code points)
  {"type":"forbidden","strings":["sorry"]}     none of these (case-insensitive) in the first 20 000 characters
  {"type":"finish_ok"}                         the answer was not cut off at the token limit

A rule this version does not know makes `evaluate` return None (cannot judge): the caller sends nothing and the run stays unknown.
This file has no dependencies beyond the standard library, because it is copied into the standalone package. The shared cases in
sdk/fixtures/rules_cases.json are run against this file and against rules.js, so the two cannot drift.
Known limits: `$` in a pattern matches before a final newline in Python only; `\\s` differs for unusual Unicode spaces; text with
characters outside the Basic Multilingual Plane counts as one character here and two in JavaScript string indexes (the JavaScript
side counts code points for `length`, but slices by UTF-16 units).
"""

from __future__ import annotations

import json
import re
from typing import Any

MAX_RULES = 20
MAX_REASONS = 8
EVAL_CAP = 262_144  # characters looked at at all (the server accepts 256 KB of text)
REGEX_CAP = 20_000  # characters a regex or a forbidden string is run on
MAX_PATTERN = 200
MAX_SCHEMA_BYTES = 16_384
MAX_SCHEMA_DEPTH = 6
MAX_ITEMS_CHECKED = 100
RULE_TYPES = ("non_empty", "json_valid", "json_schema", "required_keys", "regex", "length", "forbidden", "finish_ok")
SCHEMA_KEYWORDS = ("type", "required", "properties", "enum", "minLength", "maxLength", "items", "title", "description", "$schema")
SCHEMA_TYPES = ("string", "number", "integer", "boolean", "object", "array", "null")
_WS = " \t\n\r\x0b\x0c"
_FENCE = re.compile(r"^```[a-zA-Z0-9_-]*\s*\n(.*?)\n?```\s*$", re.DOTALL)
_CODE_BAD = re.compile(r"[^A-Za-z0-9_.-]")


def _code(prefix: str, detail: str = "") -> str:
    """A reason code: lower case, only [a-z0-9_:.-], at most 64 characters."""
    if not detail:
        return prefix[:64]
    room = 64 - len(prefix) - 1
    return (prefix + ":" + _CODE_BAD.sub("_", detail).lower()[:room])[:64]


def _reject_constant(name: str) -> Any:
    raise ValueError(name)


def _loads(text: str) -> Any:
    return json.loads(text, parse_constant=_reject_constant)  # NaN and Infinity are not JSON (JavaScript refuses them too)


def parse_json(text: str | None) -> tuple[bool, Any]:
    """Like checks.base.parse_json, without leaning on Unicode whitespace rules, so JavaScript can match it exactly."""
    if not isinstance(text, str):
        return False, None
    candidate = text.strip(_WS)
    if not candidate:
        return False, None
    fenced = _FENCE.match(candidate)
    if fenced:
        candidate = fenced.group(1).strip(_WS)
    try:
        return True, _loads(candidate)
    except (ValueError, RecursionError):
        pass
    start, end = candidate.find("{"), candidate.rfind("}")
    if start != -1 and end > start:
        try:
            return True, _loads(candidate[start : end + 1])
        except (ValueError, RecursionError):
            return False, None
    return False, None


# --------------------------------------------------------------------------- JSON values

def _kind(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, (int, float)):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "array"
    return "object"


def json_equal(a: Any, b: Any) -> bool:
    """Equality that keeps true apart from 1 (Python's == does not)."""
    ka, kb = _kind(a), _kind(b)
    if ka != kb:
        return False
    if ka == "array":
        return len(a) == len(b) and all(json_equal(x, y) for x, y in zip(a, b))
    if ka == "object":
        return set(a) == set(b) and all(json_equal(a[k], b[k]) for k in a)
    return bool(a == b)


def _is_type(value: Any, name: str) -> bool:
    kind = _kind(value)
    if name == "integer":
        return kind == "number" and (isinstance(value, int) or (isinstance(value, float) and value == value and abs(value) != float("inf") and value.is_integer()))
    return kind == name


def _path(path: list[str]) -> str:
    return ".".join(path) if path else "root"


def _schema_errors(schema: dict[str, Any], value: Any, path: list[str], out: set[str]) -> None:
    kinds = schema.get("type")
    if kinds is not None:
        names = kinds if isinstance(kinds, list) else [kinds]
        if not any(_is_type(value, n) for n in names):
            out.add(_code("schema_type", _path(path)))
            return
    enum = schema.get("enum")
    if isinstance(enum, list) and not any(json_equal(value, e) for e in enum):
        out.add(_code("schema_enum", _path(path)))
    if isinstance(value, str):
        size = len(value)
        if isinstance(schema.get("minLength"), int) and size < schema["minLength"]:
            out.add(_code("schema_short", _path(path)))
        if isinstance(schema.get("maxLength"), int) and size > schema["maxLength"]:
            out.add(_code("schema_long", _path(path)))
    if isinstance(value, dict):
        for key in schema.get("required") or []:
            if key not in value:
                out.add(_code("schema_missing", _path(path + [str(key)])))
        for key, sub in (schema.get("properties") or {}).items():
            if key in value and isinstance(sub, dict):
                _schema_errors(sub, value[key], path + [str(key)], out)
    if isinstance(value, list) and isinstance(schema.get("items"), dict):
        for index, item in enumerate(value[:MAX_ITEMS_CHECKED]):
            _schema_errors(schema["items"], item, path + [str(index)], out)


# --------------------------------------------------------------------------- evaluation

def evaluate(rules: list[dict[str, Any]], text: str | None, *, truncated: bool | None = False) -> tuple[bool, list[str]] | None:
    """(passed, reasons) for the answer, or None when a rule here is not understood (the caller then decides nothing).

    `truncated` says the provider cut the answer at its token limit (only the `finish_ok` rule reads it); None = not known (a
    streamed answer), and then a `finish_ok` rule cannot be judged."""
    if not isinstance(rules, list) or not rules or len(rules) > MAX_RULES:
        return None
    if any(not isinstance(r, dict) or r.get("type") not in RULE_TYPES for r in rules):
        return None
    body = (text if isinstance(text, str) else "")[:EVAL_CAP]
    head = body[:REGEX_CAP]
    reasons: list[str] = []
    parsed: tuple[bool, Any] | None = None

    def json_of() -> tuple[bool, Any]:
        nonlocal parsed
        if parsed is None:
            parsed = parse_json(body)
        return parsed

    for rule in rules:
        kind = rule["type"]
        if kind == "non_empty":
            if not body.strip(_WS):
                reasons.append("empty")
        elif kind == "json_valid":
            if not json_of()[0]:
                reasons.append("not_json")
        elif kind == "json_schema":
            ok, value = json_of()
            schema = rule.get("schema")
            if not isinstance(schema, dict):
                return None
            if not ok:
                reasons.append("not_json")
            else:
                found: set[str] = set()
                _schema_errors(schema, value, [], found)
                reasons.extend(sorted(found))
        elif kind == "required_keys":
            keys = rule.get("keys")
            if not isinstance(keys, list):
                return None
            ok, value = json_of()
            if not ok:
                reasons.append("not_json")
            elif not isinstance(value, dict):
                reasons.append("not_object")
            else:
                reasons.extend(_code("missing_key", str(k)) for k in keys if str(k) not in value)
        elif kind == "regex":
            pattern = rule.get("pattern")
            if not isinstance(pattern, str) or len(pattern) > MAX_PATTERN:
                return None
            try:
                found_match = re.search(pattern, head, re.ASCII) is not None
            except re.error:
                return None
            if rule.get("must", "match") == "not_match":
                if found_match:
                    reasons.append("regex_matched")
            elif not found_match:
                reasons.append("regex_no_match")
        elif kind == "length":
            size = len(body)
            if isinstance(rule.get("min"), int) and size < rule["min"]:
                reasons.append("too_short")
            if isinstance(rule.get("max"), int) and size > rule["max"]:
                reasons.append("too_long")
        elif kind == "forbidden":
            strings = rule.get("strings")
            if not isinstance(strings, list):
                return None
            low = head.lower()
            for position, bad in enumerate(strings):
                if isinstance(bad, str) and bad and bad.lower() in low:
                    reasons.append(_code("forbidden", str(position)))
        elif kind == "finish_ok":
            if truncated is None:
                return None
            if truncated:
                reasons.append("cut_off")
    unique: list[str] = []
    for reason in reasons:
        if reason not in unique:
            unique.append(reason)
    return (not unique), unique[:MAX_REASONS]


# --------------------------------------------------------------------------- save-time validation (server only)

_REGEX_FORBIDDEN = (
    (re.compile(r"\(\?<[=!]"), "lookbehind is not supported"),
    (re.compile(r"\\[1-9]|\\k<|\(\?P[=<>]|\(\?<[A-Za-z_]|\(\?'"), "backreferences and named groups are not supported"),
    (re.compile(r"\(\?[>#]|\(\?[aiLmsux-]+[:)]|\(\?\("), "atomic groups, inline flags and conditionals are not supported"),
    (re.compile(r"\\[AZzGpPhHRXKQE]"), "that escape is not supported"),
    (re.compile(r"\([^()]*[+*}][^()]*\)[+*{]"), "a repeated group that itself repeats can take far too long"),
)


def validate_regex(pattern: str) -> None:
    if not isinstance(pattern, str) or not pattern or len(pattern) > MAX_PATTERN:
        raise ValueError(f"a pattern must be 1 to {MAX_PATTERN} characters")
    for bad, why in _REGEX_FORBIDDEN:
        if bad.search(pattern):
            raise ValueError(why)
    try:
        re.compile(pattern, re.ASCII)
    except re.error as exc:
        raise ValueError(f"the pattern is not valid: {exc}") from exc


def _validate_schema(schema: Any, depth: int) -> None:
    if not isinstance(schema, dict):
        raise ValueError("a schema must be an object")
    if depth > MAX_SCHEMA_DEPTH:
        raise ValueError("the schema is nested too deeply")
    for key in schema:
        if key not in SCHEMA_KEYWORDS:
            raise ValueError(f"the schema keyword '{key}' is not supported (supported: type, required, properties, enum, minLength, maxLength, items)")
    kinds = schema.get("type")
    if kinds is not None:
        names = kinds if isinstance(kinds, list) else [kinds]
        if not names or any(n not in SCHEMA_TYPES for n in names):
            raise ValueError("type must be one of " + ", ".join(SCHEMA_TYPES))
    req = schema.get("required")
    if req is not None and not (isinstance(req, list) and all(isinstance(k, str) for k in req)):
        raise ValueError("required must be a list of names")
    if "enum" in schema and not (isinstance(schema["enum"], list) and schema["enum"]):
        raise ValueError("enum must be a non-empty list")
    for key in ("minLength", "maxLength"):
        if key in schema and not (isinstance(schema[key], int) and not isinstance(schema[key], bool) and schema[key] >= 0):
            raise ValueError(f"{key} must be a whole number of 0 or more")
    props = schema.get("properties")
    if props is not None:
        if not isinstance(props, dict):
            raise ValueError("properties must be an object")
        for sub in props.values():
            _validate_schema(sub, depth + 1)
    if "items" in schema:
        _validate_schema(schema["items"], depth + 1)


def validate_rules(config: Any) -> dict[str, Any]:
    """Check a RULES task's check_config at save time. Returns the cleaned config; raises ValueError with a plain message."""
    if not isinstance(config, dict) or not isinstance(config.get("rules"), list) or not config["rules"]:
        raise ValueError("RULES needs check_config.rules: a non-empty list of rules")
    if len(config["rules"]) > MAX_RULES:
        raise ValueError(f"at most {MAX_RULES} rules")
    cleaned: list[dict[str, Any]] = []
    for rule in config["rules"]:
        if not isinstance(rule, dict) or rule.get("type") not in RULE_TYPES:
            raise ValueError("each rule needs a type: " + ", ".join(RULE_TYPES))
        kind = rule["type"]
        if kind in ("non_empty", "json_valid", "finish_ok"):
            cleaned.append({"type": kind})
        elif kind == "json_schema":
            _validate_schema(rule.get("schema"), 0)
            if len(json.dumps(rule["schema"])) > MAX_SCHEMA_BYTES:
                raise ValueError("the schema is too large (16 KB at most)")
            cleaned.append({"type": kind, "schema": rule["schema"]})
        elif kind == "required_keys":
            keys = rule.get("keys")
            if not (isinstance(keys, list) and keys and len(keys) <= 50 and all(isinstance(k, str) and 0 < len(k) <= 100 for k in keys)):
                raise ValueError("required_keys needs keys: 1 to 50 names")
            cleaned.append({"type": kind, "keys": keys})
        elif kind == "regex":
            validate_regex(rule.get("pattern"))
            must = rule.get("must", "match")
            if must not in ("match", "not_match"):
                raise ValueError("must is 'match' or 'not_match'")
            cleaned.append({"type": kind, "pattern": rule["pattern"], "must": must})
        elif kind == "length":
            low, high = rule.get("min"), rule.get("max")
            for value in (low, high):
                if value is not None and not (isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= 10_000_000):
                    raise ValueError("min and max are whole numbers of 0 or more")
            if low is None and high is None:
                raise ValueError("length needs min, max or both")
            if low is not None and high is not None and low > high:
                raise ValueError("min cannot be more than max")
            cleaned.append({"type": kind, **({"min": low} if low is not None else {}), **({"max": high} if high is not None else {})})
        elif kind == "forbidden":
            strings = rule.get("strings")
            if not (isinstance(strings, list) and strings and len(strings) <= 50 and all(isinstance(s, str) and 0 < len(s) <= 200 for s in strings)):
                raise ValueError("forbidden needs strings: 1 to 50 texts of up to 200 characters")
            cleaned.append({"type": kind, "strings": strings})
    return {"rules": cleaned}
