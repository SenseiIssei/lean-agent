"""inbox: lists the documents in a folder over HTTP. See README.md."""
import hashlib
import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


class Index:
    """The documents in the folder, by name."""

    def __init__(self, folder):
        self.folder = Path(folder)
        self.docs = {}

    def scan(self):
        for path in self.folder.iterdir():
            if path.is_file():
                self.docs[path.name] = self.describe(path)

    def describe(self, path):
        data = path.read_bytes()
        return {
            "name": path.name,
            "size": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
        }

    def listing(self):
        return sorted(self.docs.values(), key=lambda d: d["name"])


class Handler(BaseHTTPRequestHandler):
    index = None

    def do_GET(self):
        if self.path == "/docs":
            self.send_json(self.index.listing())
        elif self.path == "/health":
            self.send_json({"ok": True})
        else:
            self.send_json({"error": "not found"}, 404)

    def send_json(self, value, status=200):
        body = json.dumps(value).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format, *args):
        pass


def main():
    if len(sys.argv) != 3:
        sys.exit("usage: python inbox.py <folder> <port>")
    index = Index(sys.argv[1])
    index.scan()
    Handler.index = index
    server = ThreadingHTTPServer(("127.0.0.1", int(sys.argv[2])), Handler)
    print(f"inbox: {len(index.docs)} documents, http://127.0.0.1:{sys.argv[2]}/docs", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
