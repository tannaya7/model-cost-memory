"""`python -m tokenheron capture-otlp --port 4318 --out FILE`: a tiny local OTLP/HTTP sink for catching one real payload.

Use it to see what a tool (Codex, Gemini CLI, ...) really sends. It listens on 127.0.0.1 only, never forwards anything, and
appends one JSON line per request to FILE: time, path, content-type, the headers (any authorization, key, token, cookie or secret
header is left out), and the body decoded when possible (JSON, or protobuf logs) or else the raw bytes in base64. An attribute named
`user.email` is blanked in decoded bodies. The file can still contain prompts if the tool is set to send them: do not share it unseen.
"""

from __future__ import annotations

import argparse
import base64
import json
import sys
import threading
import time
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable

MAX_BODY = 16 * 1024 * 1024
_SECRET = ("authorization", "key", "token", "cookie", "secret")


def _clean(value: Any) -> Any:
    """Blank every user.email attribute value in a decoded OTLP body."""
    if isinstance(value, dict):
        if value.get("key") == "user.email" and isinstance(value.get("value"), dict):
            return {**value, "value": {"stringValue": "[removed]"}}
        return {k: _clean(v) for k, v in value.items()}
    return [_clean(v) for v in value] if isinstance(value, list) else value


def entry(path: str, headers: dict[str, str], body: bytes) -> dict:
    kind = headers.get("content-type", "").split(";")[0].strip().lower()
    kept = {k: v for k, v in headers.items() if not any(s in k.lower() for s in _SECRET)}
    out: dict[str, Any] = {"time": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "path": path, "content_type": kind,
                           "headers": kept, "bytes": len(body)}
    if headers.get("content-encoding", "").lower() == "gzip":
        try:
            body = zlib.decompressobj(16 + zlib.MAX_WBITS).decompress(body, MAX_BODY)
        except zlib.error:
            pass
    decoded: Any = None
    if kind == "application/json":
        try:
            decoded = json.loads(body)
        except ValueError:
            pass
    elif "protobuf" in kind and path.rstrip("/").endswith("/v1/logs"):
        try:
            from .otlp_proto import decode_logs
            decoded = decode_logs(body)
        except Exception:  # noqa: BLE001 - a sample that cannot be decoded is saved raw instead
            pass
    if decoded is not None:
        out["decoded"] = _clean(decoded)
    else:
        out["body_base64"] = base64.b64encode(body).decode("ascii")
    return out


def make_server(out_path: Path, port: int = 4318, on_request: Callable[[dict], None] | None = None) -> ThreadingHTTPServer:
    lock = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:  # noqa: N802
            size = int(self.headers.get("content-length") or 0)
            if size > MAX_BODY:
                self.send_response(413)
                self.end_headers()
                return
            body = self.rfile.read(size)
            item = entry(self.path, {k.lower(): v for k, v in self.headers.items()}, body)
            with lock, out_path.open("a", encoding="utf8", newline="\n") as fh:
                fh.write(json.dumps(item, ensure_ascii=False) + "\n")
            if on_request:
                on_request(item)
            payload = b"{}"
            self.send_response(200)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *args: Any) -> None:  # silence the default access log
            pass

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


def main(argv: list[str] | None = None, *, out: Callable[[str], None] = print) -> int:
    parser = argparse.ArgumentParser(prog="python -m tokenheron sample-usage")
    parser.add_argument("--port", type=int, default=4318)
    parser.add_argument("--out", default="otlp-capture.jsonl")
    args = parser.parse_args(sys.argv[1:] if argv is None else argv)
    path = Path(args.out)
    try:
        server = make_server(path, args.port, lambda item: out(f"Got a sample ({item['bytes']:,} bytes)."))
    except OSError:
        out(f"Another program is using port {args.port}.")
        out(f"Next: python -m tokenheron sample-usage --port {args.port + 1}")
        return 1
    base = f"http://127.0.0.1:{server.server_address[1]}"
    out(f"Waiting for one sample from your tool (on this computer only). Nothing leaves it. Saving to {path}. Press Ctrl+C when done.")
    out(f"For developers: Gemini CLI can send to {base}; Codex can send to {base}/v1/logs.")
    out("Then use the tool once, stop this, and look at the file (it may contain what you typed if the tool sends it).")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0
