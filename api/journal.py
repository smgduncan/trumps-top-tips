"""Vercel function: serve one live journal from MongoDB Atlas as JSON."""
import json
import os
import sys
from http.server import BaseHTTPRequestHandler
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from watch import atlas  # noqa: E402


def resolve(path, fetch=atlas.fetch):
    name = parse_qs(urlparse(path).query).get("name", [""])[0]
    if name not in atlas.NAMES:
        return 400, {"error": f"Unknown journal {name!r}", "journals": sorted(atlas.NAMES)}
    try:
        data = fetch(name)
    except Exception as exc:
        return 503, {"ok": False, "type": type(exc).__name__}
    if data is None:
        return 404, {"error": f"Journal {name!r} not published yet"}
    return 200, data


class handler(BaseHTTPRequestHandler):
    def do_GET(self):
        status, body = resolve(self.path)
        payload = json.dumps(body).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(payload)
