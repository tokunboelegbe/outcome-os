"""Preview the reviewed build log only. No listing, uploads, credentials or logging."""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

BASE = Path(__file__).resolve().parents[1] / "website"
ROUTE = "/building-outcome-os/"
ASSETS = {"index.html": "text/html", "view.js": "text/javascript", "source.js": "text/javascript",
          "page.css": "text/css", "view.css": "text/css", "events.json": "application/json"}


class Handler(BaseHTTPRequestHandler):
    feed = None

    def log_message(self, *args):
        pass

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        url = urlsplit(self.path)
        if url.path in ("/", ROUTE.rstrip("/")):
            self.send_response(302)
            self.send_header("Location", ROUTE + ("?snapshot=1" if url.query == "snapshot=1" else ""))
            self.end_headers()
            return
        if url.path == "/mark.svg":
            path, mime = BASE / "mark.svg", "image/svg+xml"
        elif url.path.startswith(ROUTE) and (name := url.path[len(ROUTE):] or "index.html") in ASSETS:
            path, mime = BASE / "live" / name, ASSETS[name]
        else:
            self.send_error(404)
            return
        if path.is_symlink() or not path.is_file():
            self.send_error(404)
            return
        if path.name == "events.json" and self.feed is not None:
            data = self.feed.snapshot()
        else:
            data = path.read_bytes()
        self.send_response(200)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bind", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=4173)
    parser.add_argument("--refresh", action="store_true",
                        help="Use with python -m tools.live_preview and locked requirements")
    args = parser.parse_args()
    with ThreadingHTTPServer((args.bind, args.port), Handler) as server:
        stop = None
        if args.refresh:
            from core.activity.refresh import Feed
            Handler.feed = Feed(BASE / "live" / "events.json")
            stop = Handler.feed.start()
        try:
            server.serve_forever()
        finally:
            if stop is not None:
                stop.set()
