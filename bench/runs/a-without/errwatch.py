"""errwatch - watch a directory for .log files and serve ERROR line counts.

Usage: python errwatch.py <watched-dir>

Serves GET http://127.0.0.1:8787/stats -> {"file.log": <lines containing ERROR>, ...}
Standard library only.
"""

import json
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HOST = "127.0.0.1"
PORT = int(os.environ.get("ERRWATCH_PORT", "8787"))  # override only for testing
POLL_INTERVAL = 0.25          # seconds between directory scans
CHUNK_SIZE = 4 * 1024 * 1024  # bytes read per read() call
MAX_BYTES_PER_ROUND = 64 * 1024 * 1024  # per file per scan, keeps other files responsive
NEEDLE = b"ERROR"
TAIL_KEEP = len(NEEDLE) - 1   # bytes of an unfinished line kept to catch split needles


class FileState:
    __slots__ = ("offset", "complete", "partial_err", "tail", "file_id")

    def __init__(self, file_id):
        self.file_id = file_id
        self.reset()

    def reset(self):
        self.offset = 0            # bytes consumed so far
        self.complete = 0          # finished lines containing ERROR
        self.partial_err = False   # current unfinished line contains ERROR
        self.tail = b""            # last few bytes of the unfinished line

    @property
    def count(self):
        return self.complete + (1 if self.partial_err else 0)

    def feed(self, data):
        buf = self.tail + data
        lines = buf.split(b"\n")
        last = lines.pop()
        if lines:
            first = lines[0]
            n = 1 if (self.partial_err or NEEDLE in first) else 0
            for line in lines[1:]:
                if NEEDLE in line:
                    n += 1
            self.complete += n
            self.partial_err = NEEDLE in last
        else:
            self.partial_err = self.partial_err or NEEDLE in last
        self.tail = last[-TAIL_KEEP:] if TAIL_KEEP else b""
        self.offset += len(data)


class Watcher:
    def __init__(self, directory):
        self.directory = directory
        self.files = {}  # name -> FileState
        self.lock = threading.Lock()
        self.snapshot = {}

    def stats(self):
        with self.lock:
            return dict(self.snapshot)

    def scan(self):
        seen = set()
        try:
            entries = list(os.scandir(self.directory))
        except OSError as e:
            print(f"errwatch: cannot list {self.directory}: {e}", file=sys.stderr)
            entries = []
        for entry in entries:
            name = entry.name
            if not name.lower().endswith(".log"):
                continue
            try:
                if not entry.is_file():
                    continue
                # os.stat opens the file, so size is accurate even while another
                # process holds it open (directory-entry sizes can lag on NTFS).
                st = os.stat(entry.path)
            except OSError:
                continue
            seen.add(name)
            file_id = st.st_ino or None  # detects delete+recreate between scans
            state = self.files.get(name)
            if state is None or (file_id and state.file_id and file_id != state.file_id):
                state = FileState(file_id)
                self.files[name] = state
            if st.st_size < state.offset:
                state.reset()  # truncated or rotated in place
            if st.st_size > state.offset:
                self._read(entry.path, state)
            self._publish(name, state)
        for name in list(self.files):
            if name not in seen:
                del self.files[name]
        with self.lock:
            for name in list(self.snapshot):
                if name not in self.files:
                    del self.snapshot[name]

    def _publish(self, name, state):
        with self.lock:
            self.snapshot[name] = state.count

    def _read(self, path, state):
        try:
            with open(path, "rb", buffering=0) as f:
                f.seek(state.offset)
                budget = MAX_BYTES_PER_ROUND
                while budget > 0:
                    data = f.read(min(CHUNK_SIZE, budget))
                    if not data:
                        break
                    state.feed(data)
                    budget -= len(data)
        except OSError:
            pass  # file locked/removed; retry next round

    def run(self):
        while True:
            started = time.monotonic()
            self.scan()
            elapsed = time.monotonic() - started
            time.sleep(max(0.0, POLL_INTERVAL - elapsed))


def make_handler(watcher):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path.split("?", 1)[0] != "/stats":
                self.send_error(404)
                return
            body = json.dumps(watcher.stats()).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, fmt, *args):
            pass

    return Handler


def main():
    if len(sys.argv) != 2:
        print("usage: python errwatch.py <watched-dir>", file=sys.stderr)
        return 2
    directory = sys.argv[1]
    if not os.path.isdir(directory):
        print(f"errwatch: not a directory: {directory}", file=sys.stderr)
        return 2
    watcher = Watcher(directory)
    threading.Thread(target=watcher.run, daemon=True).start()
    server = ThreadingHTTPServer((HOST, PORT), make_handler(watcher))
    server.daemon_threads = True
    print(f"errwatch: watching {os.path.abspath(directory)}, serving http://{HOST}:{PORT}/stats",
          flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
