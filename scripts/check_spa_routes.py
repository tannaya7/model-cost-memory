"""Check that deploy/Caddyfile serves every route of the web app with 200 and junk addresses with 404.

    python scripts/check_spa_routes.py        (no dependencies; exits 1 on any problem)

It reads the routes from frontend/src/App.tsx and the @app_route pattern from deploy/Caddyfile. If you add a
route to the router, add it to the Caddyfile too, or this fails (otherwise the real page would answer 404).
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = (ROOT / "frontend" / "src" / "App.tsx").read_text(encoding="utf8")
CADDY = (ROOT / "deploy" / "Caddyfile").read_text(encoding="utf8")

JUNK = [
    "/nope",
    "/signin/extra",
    "/company",
    "/demo/company",
    "/demo/company/x/nope",
    "/join",
    "/p",
    "/projects/a/b",
    "/wp-login.php",
    "/.env",
    "/robots.txt",
    "/v2/anything",
    "/company/x/overview/more",
    "/assets",
]


def router_paths() -> set[str]:
    paths = set(re.findall(r'path:\s*"(/[^"*]*)"', APP))  # absolute routes
    legacy = re.search(r"\[((?:\s*\"/[^\"]*\",?)+)\s*\]\.map", APP)  # the older-address list
    paths |= set(re.findall(r'"(/[^"]*)"', legacy.group(1))) if legacy else set()
    roots = re.findall(r'portalPages\("([^"]+)"\)', APP)
    pages = re.findall(r"path:\s*`\$\{root\}/(\w+)`", APP)
    paths |= {f"{r}/{p}" for r in roots for p in pages}
    return {re.sub(r":[A-Za-z]+", "x", p) for p in paths}


def caddy_pattern() -> re.Pattern:
    m = re.search(r"@app_route path_regexp (\S+)", CADDY)
    if not m:
        sys.exit("no @app_route path_regexp in deploy/Caddyfile")
    return re.compile(m.group(1))


def main() -> int:
    rx, routes, bad = caddy_pattern(), router_paths(), []
    if len(routes) < 30:
        bad.append(f"parsed only {len(routes)} routes from App.tsx; the parser needs updating")
    for r in sorted(routes):
        for form in (r, r + "/"):  # a trailing slash must work too
            if not rx.match(form):
                bad.append(f"real route answers 404: {form}")
    for j in JUNK:
        if rx.match(j):
            bad.append(f"junk address answers 200: {j}")
    if "status 404" not in CADDY:
        bad.append("no 'status 404' fallback in the Caddyfile")
    for line in bad:
        print("FAIL", line)
    print(f"{len(routes)} routes checked, {len(JUNK)} junk addresses checked, {len(bad)} problems")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
