"""Run the synthetic LabLock API on the local development machine."""

import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

from lablock.api import MAX_BODY, decode_body, dispatch
from lablock.auth import LocalSessions, credentials_file
from lablock.seed import seed
from lablock.store import SQLiteStore


DEFAULT_WEB_ORIGINS = {"http://localhost:3000", "http://127.0.0.1:3000"}


def _loopback_origin(value):
    origin = urlsplit(value)
    if (
        origin.scheme != "http"
        or origin.hostname not in {"127.0.0.1", "localhost"}
        or origin.username is not None
        or origin.password is not None
        or origin.path
        or origin.query
        or origin.fragment
        or not origin.port
    ):
        raise ValueError("The local web origin must use localhost and an explicit HTTP port")
    return value


class LocalAPIHandler(BaseHTTPRequestHandler):
    server_version = "LabLock"
    sys_version = ""

    def setup(self):
        super().setup()
        self.connection.settimeout(15)

    def log_message(self, *_):
        pass

    def _write(self, status, data, headers=None):
        payload = json.dumps(data, allow_nan=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(payload)

    def _reject(self, status, message):
        self._write(status, {"error": message})

    def _handle(self):
        hosts = self.headers.get_all("Host", [])
        if len(hosts) != 1 or hosts[0] not in self.server.allowed_hosts:
            return self._reject(421, "LabLock accepts loopback hosts only")
        origins = self.headers.get_all("Origin", [])
        if len(origins) > 1 or origins and origins[0] not in self.server.allowed_origins:
            return self._reject(403, "Request origin is not allowed")
        if self.headers.get("Sec-Fetch-Site") == "cross-site":
            return self._reject(403, "Cross-site requests are disabled")
        path = self.path.split("?", 1)[0]
        if not path.startswith("/api/"):
            return self._reject(404, "LabLock route not found")
        body = {}
        if self.command == "POST":
            if self.headers.get("Transfer-Encoding"):
                return self._reject(400, "Transfer encoding is not supported")
            lengths = self.headers.get_all("Content-Length", ["0"])
            if len(lengths) != 1 or len(lengths[0]) > 8 or not lengths[0].isascii() or not lengths[0].isdigit():
                return self._reject(400, "Invalid Content-Length")
            length = int(lengths[0])
            if length > MAX_BODY:
                return self._reject(413, "Request body is too large")
            if length or path != "/api/logout":
                if self.headers.get_content_type() != "application/json":
                    return self._reject(415, "Content-Type must be application/json")
                try:
                    body = decode_body(self.rfile.read(length))
                except (TimeoutError, ValueError):
                    return self._reject(400, "Invalid JSON body")
        status, data, headers = dispatch(
            self.command, path, body, self.server.store, sessions=self.server.sessions,
            headers={"cookie": self.headers.get("Cookie")},
        )
        return self._write(status, data, headers)

    do_GET = _handle
    do_POST = _handle


def main():
    port = int(os.environ.get("LABLOCK_LOCAL_PORT", "8788"))
    if not 1 <= port <= 65_535:
        raise ValueError("LABLOCK_LOCAL_PORT must be a TCP port")
    origins = DEFAULT_WEB_ORIGINS | {f"http://localhost:{port}", f"http://127.0.0.1:{port}"}
    web_origin = os.environ.get("LABLOCK_WEB_ORIGIN")
    if web_origin:
        origins.add(_loopback_origin(web_origin))
    credential_path = credentials_file()
    sessions = LocalSessions(credential_path)
    with ThreadingHTTPServer(("127.0.0.1", port), LocalAPIHandler) as server:
        server.allowed_origins = origins
        server.allowed_hosts = {urlsplit(origin).netloc for origin in origins}
        server.store = SQLiteStore(os.environ.get("LABLOCK_DB", ".lablock/demo.sqlite3"))
        server.sessions = sessions
        seed(server.store)
        print(f"LabLock API on http://127.0.0.1:{port}", flush=True)
        print(f"Local demo credentials are in {credential_path.resolve()}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
