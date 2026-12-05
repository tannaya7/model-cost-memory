"""The dependency-free OTLP protobuf reader and receiver. The .bin fixtures were produced by the OFFICIAL encoder
(opentelemetry-proto + protobuf, in a scratch virtualenv); these tests run without those libraries installed."""

import gzip
import json
import struct
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import select

from agent_memory import otlp, otlp_proto
from agent_memory.models import CatalogEntry, Project, Run
from agent_memory.security import generate_key, hash_key

FIX = Path(__file__).parent / "fixtures"
LOGS, METRICS = "/v1/otlp/v1/logs", "/v1/otlp/v1/metrics"
PB = "application/x-protobuf"


def norm(x):
    if isinstance(x, dict):
        return {k: norm(v) for k, v in x.items() if v != []}
    return [norm(v) for v in x] if isinstance(x, list) else x


def fixture(name):
    return (FIX / f"otlp_{name}.bin").read_bytes()


@pytest.fixture
async def key(session):
    k = generate_key()
    session.add(Project(project_id="cc", api_key_hash=hash_key(k)))
    session.add(CatalogEntry(model="claude-sonnet-4-5", model_version="claude-sonnet-4-5", provider="anthropic",
                             price_in_per_mtok=Decimal("3"), price_out_per_mtok=Decimal("15")))
    await session.commit()
    return {"X-API-Key": k}


async def runs(session):
    session.expire_all()
    return (await session.execute(select(Run).where(Run.project_id == "cc").order_by(Run.created_at))).scalars().all()


@pytest.mark.parametrize("name", ["claude_code_full", "claude_code_empty", "claude_code_unicode", "batch_large"])
def test_every_fixture_decodes_to_what_the_official_encoder_wrote(name):
    expected = json.loads((FIX / f"otlp_{name}.expected.json").read_text(encoding="utf8"))
    assert norm(otlp_proto.decode_logs(fixture(name))) == norm(expected)


def test_the_two_megabyte_batch_decodes_and_the_full_event_keeps_int64_arrays_and_unicode():
    big = otlp_proto.decode_logs(fixture("batch_2mb"))
    assert len(list(otlp._records(big))) == 400 and len(fixture("batch_2mb")) > 2_000_000
    [(res, rec)] = list(otlp._records(otlp_proto.decode_logs(fixture("claude_code_full"))))
    attrs = otlp.attributes(rec["attributes"])
    assert attrs["big"] == 9007199254740993 and attrs["negative"] == -5 and attrs["flag"] is True and attrs["off"] is False
    assert attrs["input_tokens"] == 1200 and attrs["cost_usd"] == 0.0123 and res["service.name"] == "claude-code"
    tools = next(a for a in rec["attributes"] if a["key"] == "tools")["value"]["arrayValue"]["values"]
    assert tools[0] == {"stringValue": "Read"} and tools[1] == {"intValue": "3"} and tools[2]["arrayValue"]["values"] == [{"doubleValue": 1.5}]
    [(_, uni)] = list(otlp._records(otlp_proto.decode_logs(fixture("claude_code_unicode"))))
    assert otlp.attributes(uni["attributes"])["prompt"].startswith("héllo 世界")


def _lenlen(tag: int, payload: bytes) -> bytes:
    n, out = len(payload), b""
    while True:
        out, n = out + bytes([(n & 0x7F) | (0x80 if n > 0x7F else 0)]), n >> 7
        if not n:
            return bytes([tag]) + out + payload


def test_truncated_garbage_and_deep_bodies_raise_only_proto_error():
    good = fixture("claude_code_full")
    for bad in (good[:-3], good[:10], b"\xff" * 20, b"\x0a\xff\xff\xff\xff\x0f", b"\x0b", b"\x00\x01"):
        with pytest.raises(otlp_proto.ProtoError):
            otlp_proto.decode_logs(bad)
    value = _lenlen(0x0A, b"a")  # AnyValue string_value "a"
    for _ in range(40):  # arrays nested far past the limit
        value = _lenlen(0x2A, _lenlen(0x0A, value))
    kv = _lenlen(0x0A, b"k") + _lenlen(0x12, value)
    body = _lenlen(0x0A, _lenlen(0x12, _lenlen(0x12, _lenlen(0x32, kv))))
    with pytest.raises(otlp_proto.ProtoError):
        otlp_proto.decode_logs(body)


def test_a_double_value_and_unknown_fields_are_read_or_skipped():
    value = b"\x21" + struct.pack("<d", 2.5)
    kv = _lenlen(0x0A, b"d") + _lenlen(0x12, value) + b"\x38\x07"  # unknown varint field 7 inside the KeyValue
    assert otlp_proto._key_value(kv, 0) == {"key": "d", "value": {"doubleValue": 2.5}}


async def test_a_protobuf_event_makes_the_same_run_as_the_json_one(client, key, session):
    r = await client.post(LOGS, content=fixture("claude_code_full"), headers={"content-type": PB, **key})
    assert r.status_code == 200 and r.json() == {"partialSuccess": {}}
    [pb] = await runs(session)
    assert (pb.tokens_in, pb.tokens_out, pb.cache_read_tokens, pb.cache_write_tokens, pb.cache_write_1h_tokens) == (1200, 340, 50000, 8000, 5000)
    assert pb.latency_ms == 2300 and pb.effort == "high" and pb.trace_id == "prompt-1" and pb.span_id == "req_001"
    assert pb.prompt == "[not sent]" and pb.output == "[withheld]" and pb.price_status == "PRICED"
    # the JSON form of the same event is the same run (same id): sending it afterwards stores nothing new
    expected = json.loads((FIX / "otlp_claude_code_full.expected.json").read_text(encoding="utf8"))
    r = await client.post(LOGS, content=json.dumps(expected), headers={"content-type": "application/json", **key})
    assert r.status_code == 200 and len(await runs(session)) == 1


async def test_an_event_with_no_attributes_is_skipped_not_an_error(client, key, session):
    r = await client.post(LOGS, content=fixture("claude_code_empty"), headers={"content-type": PB, **key})
    assert r.status_code == 200 and await runs(session) == []


async def test_gzip_works_for_protobuf_and_json_and_bad_gzip_is_400(client, key, session):
    body = gzip.compress(fixture("claude_code_full"))
    r = await client.post(LOGS, content=body, headers={"content-type": PB, "content-encoding": "gzip", **key})
    assert r.status_code == 200 and len(await runs(session)) == 1
    j = json.dumps({"resourceLogs": []}).encode()
    r = await client.post(LOGS, content=gzip.compress(j), headers={"content-type": "application/json", "content-encoding": "gzip", **key})
    assert r.status_code == 200
    r = await client.post(LOGS, content=b"not gzip", headers={"content-type": PB, "content-encoding": "gzip", **key})
    assert r.status_code == 400
    r = await client.post(LOGS, content=b"x", headers={"content-type": PB, "content-encoding": "br", **key})
    assert r.status_code == 415


async def test_a_gzip_bomb_is_413(client, key):
    bomb = gzip.compress(b"\x00" * (otlp.MAX_BODY + 1000))
    assert len(bomb) < 10_000
    r = await client.post(LOGS, content=bomb, headers={"content-type": PB, "content-encoding": "gzip", **key})
    assert r.status_code == 413


async def test_bad_oversize_and_wrong_type_bodies_get_clean_status_codes(client, key, session):
    good = fixture("claude_code_full")
    for bad in (good[:-3], b"\xff" * 30, b"\x0a\xff\xff\xff\xff\x0f"):
        r = await client.post(LOGS, content=bad, headers={"content-type": PB, **key})
        assert r.status_code == 400 and "Traceback" not in r.text
    r = await client.post(LOGS, content=b"\x00" * (otlp.MAX_BODY + 5), headers={"content-type": PB, **key})
    assert r.status_code == 413
    r = await client.post(LOGS, content=good, headers={"content-type": "text/plain", **key})
    assert r.status_code == 415
    assert await runs(session) == []


async def test_metrics_accepts_a_well_formed_protobuf_body_as_a_heartbeat(client, key):
    r = await client.post(METRICS, content=fixture("claude_code_full"), headers={"content-type": PB, **key})
    assert r.status_code == 200
    assert (await client.get("/v1/otlp/status", headers=key)).json()["first_event_at"]
    r = await client.post(METRICS, content=b"\xff\xff", headers={"content-type": PB, **key})
    assert r.status_code == 400
