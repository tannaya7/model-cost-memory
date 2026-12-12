"""A small, dependency-free reader for OTLP protobuf logs (ExportLogsServiceRequest), for the telemetry receiver.

It returns the same dict shape the OTLP/JSON body has (`resourceLogs` -> `scopeLogs` -> `logRecords`, attributes as
`{"key", "value": {"stringValue" | "intValue" (a string, like JSON) | ...}}`), so the one mapper in otlp.py serves both.
Field numbers are from opentelemetry/proto/{collector/logs,logs,common,resource}/v1/*.proto. Checked against the official
encoder with the fixtures tests/fixtures/otlp_*.bin. Unknown fields are skipped. Anything malformed raises `ProtoError`
(a ValueError), which the receiver turns into a plain 400. Nesting and counts are bounded, so a hostile body cannot loop.
"""

from __future__ import annotations

import base64
import struct
from typing import Any, Iterator

MAX_DEPTH = 8


class ProtoError(ValueError):
    pass


def _varint(buf: bytes, pos: int) -> tuple[int, int]:
    result = shift = 0
    while True:
        if pos >= len(buf) or shift > 63:
            raise ProtoError("truncated or oversized varint")
        byte = buf[pos]
        pos += 1
        result |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return result, pos
        shift += 7


def _fields(buf: bytes) -> Iterator[tuple[int, int, Any]]:
    """(field number, wire type, value): an int for varint/fixed, bytes for length-delimited."""
    pos, end = 0, len(buf)
    while pos < end:
        tag, pos = _varint(buf, pos)
        number, wire = tag >> 3, tag & 7
        if number == 0:
            raise ProtoError("field number 0")
        if wire == 0:
            value, pos = _varint(buf, pos)
        elif wire == 1 or wire == 5:
            size = 8 if wire == 1 else 4
            if pos + size > end:
                raise ProtoError("truncated fixed field")
            value, pos = int.from_bytes(buf[pos:pos + size], "little"), pos + size
        elif wire == 2:
            size, pos = _varint(buf, pos)
            if pos + size > end:
                raise ProtoError("length runs past the end")
            value, pos = buf[pos:pos + size], pos + size
        else:
            raise ProtoError("unsupported wire type")
        yield number, wire, value


def _str(value: Any) -> str:
    if not isinstance(value, (bytes, bytearray)):
        raise ProtoError("expected a string")
    return bytes(value).decode("utf8", errors="replace")


def _sub(value: Any) -> bytes:
    if not isinstance(value, (bytes, bytearray)):
        raise ProtoError("expected a message")
    return bytes(value)


def _signed(n: int) -> int:
    return n - (1 << 64) if n >= 1 << 63 else n


def any_value(buf: bytes, depth: int = 0) -> dict:
    if depth > MAX_DEPTH:
        raise ProtoError("values nested too deeply")
    out: dict = {}
    for number, wire, value in _fields(buf):
        if number == 1 and wire == 2:
            out = {"stringValue": _str(value)}
        elif number == 2 and wire == 0:
            out = {"boolValue": value != 0}
        elif number == 3 and wire == 0:
            out = {"intValue": str(_signed(value))}
        elif number == 4 and wire == 1:
            out = {"doubleValue": struct.unpack("<d", value.to_bytes(8, "little"))[0]}
        elif number == 5 and wire == 2:
            out = {"arrayValue": {"values": [any_value(_sub(v), depth + 1) for n, w, v in _fields(_sub(value)) if n == 1 and w == 2]}}
        elif number == 6 and wire == 2:
            out = {"kvlistValue": {"values": key_values(_sub(value), depth + 1)}}
        elif number == 7 and wire == 2:
            out = {"bytesValue": base64.b64encode(_sub(value)).decode("ascii")}
    return out


def _key_value(buf: bytes, depth: int) -> dict:
    key, val = "", {}
    for number, wire, value in _fields(buf):
        if number == 1 and wire == 2:
            key = _str(value)
        elif number == 2 and wire == 2:
            val = any_value(_sub(value), depth)
    return {"key": key, "value": val}


def key_values(buf: bytes, depth: int = 0) -> list[dict]:
    """The `values` of a KeyValueList (field 1, repeated KeyValue)."""
    return [_key_value(_sub(v), depth) for n, w, v in _fields(buf) if n == 1 and w == 2]


def _record(buf: bytes) -> dict:
    rec: dict = {"attributes": []}
    for number, wire, value in _fields(buf):
        if number == 1 and wire == 1:
            rec["timeUnixNano"] = str(value)
        elif number == 11 and wire == 1:
            rec["observedTimeUnixNano"] = str(value)
        elif number == 2 and wire == 0:
            rec["severityNumber"] = value
        elif number == 3 and wire == 2:
            rec["severityText"] = _str(value)
        elif number == 5 and wire == 2:
            rec["body"] = any_value(_sub(value))
        elif number == 6 and wire == 2:
            rec["attributes"].append(_key_value(_sub(value), 0))
    return rec


def _scope(buf: bytes) -> dict:
    scope: dict = {"logRecords": []}
    for number, wire, value in _fields(buf):
        if number == 1 and wire == 2:
            name = [_str(v) for n, w, v in _fields(_sub(value)) if n == 1 and w == 2]
            scope["scope"] = {"name": name[0] if name else ""}
        elif number == 2 and wire == 2:
            scope["logRecords"].append(_record(_sub(value)))
    return scope


def _resource_logs(buf: bytes) -> dict:
    out: dict = {"scopeLogs": []}
    for number, wire, value in _fields(buf):
        if number == 1 and wire == 2:
            out["resource"] = {"attributes": [_key_value(_sub(v), 0) for n, w, v in _fields(_sub(value)) if n == 1 and w == 2]}
        elif number == 2 and wire == 2:
            out["scopeLogs"].append(_scope(_sub(value)))
    return out


def decode_logs(body: bytes) -> dict:
    """ExportLogsServiceRequest -> the OTLP/JSON dict. Raises ProtoError on a malformed body."""
    try:
        return {"resourceLogs": [_resource_logs(_sub(v)) for n, w, v in _fields(body) if n == 1 and w == 2]}
    except (struct.error, OverflowError, RecursionError) as exc:  # defensive: nothing but ProtoError leaves this module
        raise ProtoError(str(exc)) from exc


def check_wellformed(body: bytes) -> None:
    """Metrics are not stored: it is enough that the body is a valid protobuf message at the top level."""
    for _ in _fields(body):
        pass
