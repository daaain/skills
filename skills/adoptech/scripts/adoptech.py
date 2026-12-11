#!/usr/bin/env python3
"""Minimal client for the Adoptech API (standard library only).

Usage:
  adoptech.py get /risks status=approved --all --fields id,name,owner.name
  adoptech.py post /actions --data '{"title": "...", "due_date": "2027-01-31"}'
  adoptech.py patch /risks/ID --data @changes.json
  adoptech.py delete /actions/ID

Config (environment):
  ADOPTECH_API_KEY   required, sent as a bearer token
  ADOPTECH_API_URL   optional, defaults to https://api.portal.adoptech.co.uk/v1

Output is JSON on stdout. On an HTTP error the API's error body goes to stderr
with the status code, and the exit code is 1.
"""
import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

DEFAULT_URL = "https://api.portal.adoptech.co.uk/v1"
MAX_PER_PAGE = 100
MAX_RETRIES = 3


class ApiError(Exception):
    def __init__(self, status, body):
        super().__init__(f"HTTP {status}")
        self.status = status
        self.body = body


def request(method, path, params=None, body=None):
    base = os.environ.get("ADOPTECH_API_URL", DEFAULT_URL).rstrip("/")
    key = os.environ.get("ADOPTECH_API_KEY")
    if not key:
        sys.exit("ADOPTECH_API_KEY is not set")
    url = base + "/" + path.lstrip("/")
    if params:
        url += "?" + urllib.parse.urlencode(params)
    headers = {"Authorization": f"Bearer {key}", "Accept": "application/json"}
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"

    for attempt in range(MAX_RETRIES + 1):
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req) as resp:
                raw = resp.read()
                return json.loads(raw) if raw else None
        except urllib.error.HTTPError as err:
            raw = err.read()
            # 429 means the request was refused, so a retry cannot duplicate a write.
            if err.code == 429 and attempt < MAX_RETRIES:
                wait = int(err.headers.get("Retry-After") or 0) or 2 ** (attempt + 2)
                print(f"rate limited, retrying in {wait}s", file=sys.stderr)
                time.sleep(wait)
                continue
            try:
                parsed = json.loads(raw)
            except ValueError:
                parsed = raw.decode(errors="replace")[:500]
            raise ApiError(err.code, parsed) from None


def get_all(path, params):
    """Follow pagination, returning every item with combined meta."""
    params = {**params, "per_page": MAX_PER_PAGE, "page": 1}
    items = []
    while True:
        page = request("GET", path, params)
        items.extend(page["data"])
        meta = page["meta"]
        if meta["page"] >= meta["total_pages"]:
            return {"data": items, "meta": {"total_entries": meta["total_entries"]}}
        params["page"] += 1


def pluck(item, dotted):
    for part in dotted.split("."):
        if not isinstance(item, dict):
            return None
        item = item.get(part)
    return item


def project(result, fields):
    """Keep only the named (dot-path) fields of each record, to keep output small."""
    def one(item):
        return {f: pluck(item, f) for f in fields}

    if isinstance(result, dict) and isinstance(result.get("data"), list):
        return {**result, "data": [one(i) for i in result["data"]]}
    if isinstance(result, dict) and isinstance(result.get("data"), dict):
        return {**result, "data": one(result["data"])}
    if isinstance(result, dict):
        return one(result)
    return result


def read_body(arg):
    if arg is None:
        return None
    if arg == "-":
        return json.load(sys.stdin)
    if arg.startswith("@"):
        with open(arg[1:]) as fh:
            return json.load(fh)
    return json.loads(arg)


def parse_params(pairs):
    params = {}
    for pair in pairs:
        if "=" not in pair:
            sys.exit(f"query parameter {pair!r} must look like key=value")
        k, v = pair.split("=", 1)
        params[k] = v
    return params


def main(argv=None):
    p = argparse.ArgumentParser(description="Call the Adoptech API.")
    p.add_argument("method", choices=["get", "post", "patch", "delete"])
    p.add_argument("path", help="e.g. /risks or /risks/ID")
    p.add_argument("params", nargs="*", help="query parameters as key=value")
    p.add_argument("--data", help="JSON body: inline, @file.json, or - for stdin")
    p.add_argument("--all", action="store_true", help="GET every page (per_page=100)")
    p.add_argument("--fields", help="comma-separated dot paths to keep, e.g. id,name,owner.email")
    p.add_argument("--compact", action="store_true", help="one-line JSON output")
    args = p.parse_args(argv)

    method = args.method.upper()
    params = parse_params(args.params)
    body = read_body(args.data)
    if method == "POST" and isinstance(body, dict) and "idempotency_key" not in body:
        body["idempotency_key"] = str(uuid.uuid4())
        print(f"idempotency_key: {body['idempotency_key']}", file=sys.stderr)

    try:
        if method == "GET" and args.all:
            result = get_all(args.path, params)
        else:
            result = request(method, args.path, params, body)
    except ApiError as err:
        print(json.dumps({"status": err.status, "body": err.body}), file=sys.stderr)
        return 1

    if result is None:
        print(json.dumps({"status": "ok", "body": None}))
        return 0
    if args.fields:
        result = project(result, [f.strip() for f in args.fields.split(",") if f.strip()])
    print(json.dumps(result, indent=None if args.compact else 2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
