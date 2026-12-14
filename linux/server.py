#!/usr/bin/env python3
"""Small stateless release endpoint. The readiness check uses the real read path."""
import argparse
import hashlib
import json
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


def load_release(path, digest):
    content = path.read_bytes()
    if hashlib.sha256(content).hexdigest() != digest:
        raise ValueError("checksum mismatch")
    if not re.fullmatch(rb"release-[0-9]+[.][0-9]+[.][0-9]+\n?", content):
        raise ValueError("invalid release marker")
    return content.decode("ascii").strip()


class Handler(BaseHTTPRequestHandler):
    server_version = "release"
    sys_version = ""
    timeout = 4

    def do_GET(self):
        if self.path == "/livez":
            self.reply(200, {"live": True})
        elif self.path in ("/", "/readyz"):
            try:
                version = load_release(self.server.release, self.server.digest)
            except (OSError, ValueError) as problem:
                self.log_error("release unavailable (%s)", type(problem).__name__)
                self.reply(503, {"ready": False})
                return
            self.reply(200, {"ready": True} if self.path == "/readyz" else {"release": version})
        else:
            self.reply(404, {"error": "not found"})

    def reply(self, code, data):
        body = (json.dumps(data, separators=(",", ":")) + "\n").encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--bind", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--directory", type=Path, default=Path("/opt/recovery"))
    args = parser.parse_args()
    with ThreadingHTTPServer((args.bind, args.port), Handler) as httpd:
        httpd.release = args.directory / "active.txt"
        httpd.digest = (args.directory / "release.sha256").read_text().strip()
        print(f"listening {httpd.server_port}", flush=True)
        httpd.serve_forever()


if __name__ == "__main__":
    main()
