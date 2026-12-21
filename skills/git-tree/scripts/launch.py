"""Start a short-lived, loopback-only panel for one project."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import secrets
import subprocess
import sys
import threading
import time

from repository import Repository, GitError


ASSETS = Path(__file__).resolve().parents[1] / "assets"
FILES = {"": ("index.html", "text/html"), "style.css": ("style.css", "text/css"),
         "app.js": ("app.js", "text/javascript"), "graph.js": ("graph.js", "text/javascript")}


class Panel(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass  # Keep the private session URL out of access logs.

    def reply(self, code, body=b"", mime="application/json"):
        if not isinstance(body, bytes):
            body = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; object-src 'none'; "
                         "style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if body:
            self.wfile.write(body)

    def handle_request(self, post):
        server = self.server
        if self.headers.get("Host") != server.host or not self.path.startswith(server.prefix):
            return self.reply(404)
        route = self.path[len(server.prefix):]
        if not post and route in FILES:
            name, mime = FILES[route]
            return self.reply(200, (ASSETS / name).read_bytes(), mime)
        if self.headers.get("X-Git-Tree") != "1":
            return self.reply(403)
        with server.lock:
            server.last = time.monotonic()
            if post and route == "action":
                if (self.headers.get("Origin") != "http://" + server.host or
                        self.headers.get_content_type() != "application/json"):
                    return self.reply(403)
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 < size <= 65536:
                    return self.reply(400)
                data = json.loads(self.rfile.read(size))
                if not isinstance(data, dict) or not all(isinstance(v, (str, bool)) for v in data.values()):
                    return self.reply(400)
                return self.reply(200, {"message": server.repo.action(data)})
            if not post and route in ("state", "remote"):
                state = server.repo.state(route == "remote")
                if self.headers.get("If-None-Match") == state["version"]:
                    return self.reply(304)
                return self.reply(200, state)
            return self.reply(404)

    def respond(self, post):
        self.connection.settimeout(15)
        try:
            self.handle_request(post)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except (GitError, OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            self.reply(409, {"error": str(exc)})

    def do_GET(self):
        self.respond(False)

    def do_POST(self):
        self.respond(True)


def serve(folder):
    with ThreadingHTTPServer(("127.0.0.1", 0), Panel) as server:
        server.repo = Repository(folder)
        server.prefix = "/" + secrets.token_urlsafe(24) + "/"
        server.host = "127.0.0.1:" + str(server.server_port)
        server.lock = threading.Lock()
        server.timeout = 10
        server.last = time.monotonic()
        print("http://" + server.host + server.prefix, flush=True)
        while time.monotonic() - server.last < 1800:
            server.handle_request()


if __name__ == "__main__":
    if sys.argv[1:2] == ["--serve"]:
        serve(sys.argv[2])
    else:
        folder = Path(sys.argv[1] if len(sys.argv) > 1 else ".").resolve(strict=True)
        process = subprocess.Popen([sys.executable, "-B", str(Path(__file__).resolve()),
                                    "--serve", str(folder)], start_new_session=True,
                                   stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                   stderr=subprocess.DEVNULL, text=True)
        url = process.stdout.readline().strip()
        if not url:
            sys.exit("Could not start git-tree. Check project and loopback permissions.")
        print(url)
