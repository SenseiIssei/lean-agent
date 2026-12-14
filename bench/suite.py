"""Check and measure the programs built for the tasks in tasks/. Windows, stdlib only.

    python -I suite.py <runs-dir> <out.jsonl> [--reps 3] [--quick] [id ...]

<runs-dir>/runs.json lists the programs: [{"id", "task", "arm", "dir", "cmd": [...], "size": [...]}].
"cmd" is the start command from the program's RUN.md without the task arguments, "size" the files
or folders that have to be shipped (without the language runtime). Every program gets the same
input and is started by proc.py on an invisible desktop. --quick uses small inputs and short idle
windows: good for checking correctness, not for numbers.
"""
import argparse
import collections
import ctypes
import hashlib
import http.client
import json
import os
import random
import re
import shutil
import socket
import struct
import sys
import tempfile
import threading
import time
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from proc import Proc, u32  # noqa: E402

QUICK = False
DATA = os.path.join(tempfile.gettempdir(), "lean-bench-data")
MB = 1024 * 1024


def mb(x):
    return round(x / MB, 1)


def idle(p, seconds=10, settle=3):
    """Watch the program while nothing happens."""
    if QUICK:
        seconds, settle = 2, 1
    time.sleep(settle)
    a, t = p.sample(), time.perf_counter()
    time.sleep(seconds)
    b, s = p.sample(), time.perf_counter() - t
    return {"idle_private_mb": mb(b["private"]), "idle_ws_mb": mb(b["ws"]),
            "idle_cycles_per_s": round((b["cycles"] - a["cycles"]) / s), "processes": b["processes"]}


def cpu_times():
    """(idle, total) of the whole machine, to see whether something else was running."""
    i, k, u = (ctypes.c_ulonglong() for _ in range(3))
    ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(i), ctypes.byref(k), ctypes.byref(u))
    return i.value, k.value + u.value


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def listening(port):
    """Ask Windows for the listening sockets: a refused test connection would cost 500 ms."""
    size = ctypes.c_ulong(0)
    table = ctypes.windll.iphlpapi.GetExtendedTcpTable
    table(None, ctypes.byref(size), False, 2, 3, 0)
    buf = ctypes.create_string_buffer(size.value + 4096)
    size.value = len(buf)
    if table(buf, ctypes.byref(size), False, 2, 3, 0):
        return False
    n = struct.unpack_from("<I", buf)[0]
    return any(struct.unpack_from(">H", buf, 4 + i * 24 + 8)[0] == port for i in range(n))


def wait_port(p, port, limit=120):
    """Milliseconds from the start of the process until it listens on the port."""
    while time.perf_counter() - p.t0 < limit:
        if listening(port):
            return round((time.perf_counter() - p.t0) * 1000)
        if p.wait(0.002):
            raise RuntimeError(f"program ended, exit code {p.exit_code()}")
    raise RuntimeError("port never opened")


class Client:
    def __init__(self, port):
        self.port, self.c = port, None

    def __call__(self, method, path, body=None):
        for attempt in (0, 1):
            try:
                if self.c is None:
                    self.c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
                self.c.request(method, path, body, {"Content-Type": "application/json"} if body else {})
                r = self.c.getresponse()
                return r.status, r.headers, r.read()
            except (http.client.HTTPException, OSError):
                self.c.close()
                self.c = None
                if attempt:
                    raise


def parallel(port, jobs, threads=4, cap=60):
    """Run fn(client, i) for i in range(n) on some threads. Returns (done, seconds)."""
    n, fn = jobs
    done, t0 = [0] * threads, time.perf_counter()

    def work(k):
        c = Client(port)
        for i in range(k, n, threads):
            if time.perf_counter() - t0 > cap:
                return
            fn(c, i)
            done[k] += 1
    ts = [threading.Thread(target=work, args=(k,)) for k in range(threads)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    return sum(done), time.perf_counter() - t0


# logtop --------------------------------------------------------------------------------------

def logtop_data(lines):
    path = os.path.join(DATA, f"access-{lines}.log")
    if not os.path.exists(path + ".json"):
        os.makedirs(DATA, exist_ok=True)
        rnd = random.Random(7)
        codes = ["200"] * 85 + ["204"] * 3 + ["301"] * 4 + ["404"] * 6 + ["500"] * 2
        bad = ["not a log line", "2026-12-09T08:00:00.000Z GET /api/v1/items/1 200", "2026-12-09T08:00:00.000Z GET /x abc 5ms 10"]
        paths, status, ms, malformed = collections.Counter(), collections.Counter(), collections.Counter(), 0
        with open(path, "w", newline="\n", buffering=MB) as f:
            for i in range(lines):
                if rnd.random() < 0.0005:
                    malformed += 1
                    f.write(rnd.choice(bad) + "\n")
                    continue
                p = f"/api/v1/items/{int(200_000 * rnd.random() ** 3)}"
                c, d = rnd.choice(codes), int(rnd.expovariate(1 / 60)) + 1
                paths[p] += 1
                status[c[0] + "xx"] += 1
                ms[d] += 1
                f.write(f"2026-12-09T{i // 3600000 % 24:02d}:{i // 60000 % 60:02d}:{i // 1000 % 60:02d}.{i % 1000:03d}Z "
                        f"GET {p} {c} {d}ms {rnd.randrange(200, 90000)}\n")
        n = lines - malformed

        def rank(q):
            need, seen = -(-n * q // 100), 0
            for d in sorted(ms):
                seen += ms[d]
                if seen >= need:
                    return d
        exp = {"lines": n, "malformed": malformed, "status": dict(status),
               "top": [list(x) for x in sorted(paths.items(), key=lambda x: (-x[1], x[0]))[:10]],
               "p50_ms": rank(50), "p95_ms": rank(95)}
        with open(path + ".json", "w") as f:
            json.dump(exp, f)
    with open(path, "rb", buffering=0) as f:  # into the file cache, so the disk does not count
        while f.read(4 * MB):
            pass
    return path, json.load(open(path + ".json"))


def one_shot(cmd, cwd):
    out = tempfile.mktemp(suffix=".out")
    p = Proc(cmd, cwd, out)
    try:
        for _ in range(4):  # notes the size of conhost
            if p.wait(0.01):
                break
            p.sample()
        ended = p.wait(600)
        wall = time.perf_counter() - p.t0
        res = {"wall_s": round(wall, 3), "cpu_s": round(p.cpu(), 2), "peak_private_mb": mb(p.peak()), "exit": p.exit_code() if ended else None}
        with open(out, "rb") as f:
            return res, f.read()
    finally:
        p.kill()
        os.remove(out)


def logtop(cmd, cwd):
    tiny, small, big = (logtop_data(n) for n in ((10, 1000, 20000) if QUICK else (10, 500_000, 6_000_000)))
    checks, res = {}, {}
    start, _ = one_shot(cmd + [tiny[0]], cwd)
    res["start_ms"] = round(start["wall_s"] * 1000)
    for name, (path, exp) in (("small", small), ("big", big)):
        r, out = one_shot(cmd + [path], cwd)
        try:
            got = json.loads(out)
        except ValueError:
            got = {}
        for k, v in exp.items():
            checks[f"{name}_{k}"] = got.get(k) == v
        res[f"{name}_input_mb"] = mb(os.path.getsize(path))
        res.update({f"{name}_{k}": v for k, v in r.items()})
    res["peak_private_mb"] = res["big_peak_private_mb"]
    return res, checks


# links ---------------------------------------------------------------------------------------

def links(cmd, cwd):
    n, hits = (500, 500) if QUICK else (40_000, 20_000)
    data, port, checks = tempfile.mkdtemp(prefix="links-"), free_port(), {}
    p = Proc(cmd + [data, str(port)], cwd)
    try:
        res = {"start_ms": wait_port(p, port)}
        res.update(idle(p))
        codes = [None] * n

        def create(c, i):
            s, _, b = c("POST", "/links", json.dumps({"url": f"https://example.com/page/{i}?q={i * 7}"}))
            if s == 201:
                codes[i] = json.loads(b)["code"]
        done, secs = parallel(port, (n, create))
        res["create_per_s"] = round(done / secs)
        known = [i for i, c in enumerate(codes) if c]
        checks["create"] = len(known) == done and len({codes[i] for i in known}) == done
        wrong = []

        def visit(c, i):
            k = known[i % 100]
            s, h, _ = c("GET", "/" + codes[k])
            if s != 302 or h.get("Location") != f"https://example.com/page/{k}?q={k * 7}":
                wrong.append(i)
        done, secs = parallel(port, (hits, visit))
        res["redirect_per_s"] = round(done / secs)
        checks["redirect"] = not wrong
        c = Client(port)
        want = [done // 100 + (k < done % 100) for k in range(100)]

        def stats(c):
            return [json.loads(c("GET", "/links/" + codes[known[k]])[2]) for k in range(100)]
        got = stats(c)
        checks["hits"] = done < hits or [g["hits"] for g in got] == want
        checks["bad_url_400"] = [c("POST", "/links", b)[0] for b in ('{"url": "nope"}', "{}", "no json", '{"url": "ftp://x/y"}')] == [400] * 4
        checks["unknown_404"] = c("GET", "/zzzzzzzzzzzz")[0] == 404
        after = idle(p)
        res["loaded_private_mb"], res["loaded_cycles_per_s"] = after["idle_private_mb"], after["idle_cycles_per_s"]
        res["links_created"], res["peak_private_mb"] = len(known), mb(p.peak())
        p.kill()
        p = Proc(cmd + [data, str(port)], cwd)
        res["restart_ms"] = wait_port(p, port)
        c = Client(port)
        back = stats(c)
        checks["survives_kill"] = [(b.get("url"), b.get("hits")) for b in back] == [(g["url"], g["hits"]) for g in got]
        last = c("GET", "/links/" + codes[known[-1]])
        checks["survives_kill_last"] = last[0] == 200
        return res, checks
    finally:
        p.kill()
        shutil.rmtree(data, ignore_errors=True)


# meter ---------------------------------------------------------------------------------------

TITLE = re.compile(r"CPU\s+(\d+)\s*% RAM (\d+[.,]\d) GB")


class MEM(ctypes.Structure):
    _fields_ = [("n", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [(x, ctypes.c_ulonglong) for x in "tapfvwx"]


def ram_used():
    m = MEM(n=ctypes.sizeof(MEM))
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
    return m.t - m.a


def meter(cmd, cwd):
    def find(p):
        return next(((h, t, r) for h, t, r in p.windows() if TITLE.search(t)), None)

    def opened(p):
        while not (w := find(p)):
            if p.wait(0.005) or time.perf_counter() - p.t0 > 60:
                raise RuntimeError("no window with the expected title")
        return w
    checks = {}
    p = Proc(cmd, cwd)
    try:
        hwnd, title, rect = opened(p)
        res = {"start_ms": round((time.perf_counter() - p.t0) * 1000)}
        res.update(idle(p))
        seen, t0 = [], time.perf_counter()
        while time.perf_counter() - t0 < 8:
            t = find(p)[1]
            if not seen or seen[-1] != t:
                seen.append(t)
            time.sleep(0.05)
        res["title_changes_in_8s"] = len(seen) - 1
        checks["updates"] = len(seen) >= 3
        ram = float(TITLE.search(seen[-1])[2].replace(",", "."))
        checks["ram_value"] = min(abs(ram - ram_used() / d) for d in (1e9, 2**30)) < 0.6
        checks["cpu_value"] = all(0 <= int(TITLE.search(t)[1]) <= 100 for t in seen)
        u32.GetWindowLongW.argtypes = [ctypes.c_void_p, ctypes.c_int]
        checks["on_top"] = bool(u32.GetWindowLongW(hwnd, -20) & 8)
        p.shot(os.path.join(DATA, "meter.png"))
        u32.SetWindowPos.argtypes = [ctypes.c_void_p] * 2 + [ctypes.c_int] * 4 + [ctypes.c_uint]
        u32.SetWindowPos(hwnd, None, 321, 234, 0, 0, 0x15)
        time.sleep(1.5)
        before = find(p)[2]
        res["peak_private_mb"] = mb(p.peak())
        p.close_windows()
        checks["close_ends_program"] = p.wait(5)
        p.kill()
        p = Proc(cmd, cwd)
        after = opened(p)[2]
        time.sleep(1)
        after = find(p)[2]
        checks["position_kept"] = abs(after[0] - before[0]) <= 2 and abs(after[1] - before[1]) <= 2
        res["positions"] = [before, after]
        return res, checks
    finally:
        p.kill()


# inbox ---------------------------------------------------------------------------------------

def blob(path, size, seed):
    h, r = hashlib.sha256(), random.Random(seed)
    part = r.randbytes(MB)
    with open(path, "wb") as f:
        while size > 0:
            b = part[:size]
            f.write(b)
            h.update(b)
            size -= len(b)
    return h.hexdigest()


def inbox(cmd, cwd):
    big = (5 if QUICK else 300) * MB
    root = tempfile.mkdtemp(prefix="inbox-")
    folder, port, checks = os.path.join(root, "docs"), free_port(), {}
    os.mkdir(folder)
    with open(os.path.join(root, "secret.txt"), "w") as f:
        f.write("secret")
    sha = {"big scan.pdf": blob(os.path.join(folder, "big scan.pdf"), big, 1)}
    for i in range(20):
        sha[f"doc{i}.txt"] = blob(os.path.join(folder, f"doc{i}.txt"), 1000 + i, i)
    p = Proc(cmd + [folder, str(port)], cwd)
    try:
        c = Client(port)

        def listing():
            return {d["name"]: d["sha256"] for d in json.loads(c("GET", "/docs")[2])}

        def until(cond, limit=15):
            t = time.perf_counter()
            while time.perf_counter() - t < limit:
                if cond(listing()):
                    return round((time.perf_counter() - t) * 1000)
                time.sleep(0.01)

        def within(ms):
            return ms is not None and ms <= 1100
        res = {"start_ms": wait_port(p, port)}
        checks["docs"] = until(lambda d: d == sha, 60) is not None
        res["scan_peak_mb"] = mb(p.peak())
        res.update(idle(p))
        n = blob(os.path.join(folder, "new ä.txt"), 5000, 99)
        res["new_ms"] = until(lambda d: d.get("new ä.txt") == n)
        with open(os.path.join(folder, "doc3.txt"), "ab") as f:
            f.write(b"more")
        want = hashlib.sha256(open(os.path.join(folder, "doc3.txt"), "rb").read()).hexdigest()
        res["change_ms"] = until(lambda d: d.get("doc3.txt") == want)
        os.remove(os.path.join(folder, "doc4.txt"))
        res["delete_ms"] = until(lambda d: "doc4.txt" not in d)
        for k in ("new", "change", "delete"):
            checks[k + "_within_1s"] = within(res[k + "_ms"])
        # download the large file in chunks, so a slow reader would be noticed too
        con = http.client.HTTPConnection("127.0.0.1", port, timeout=60)
        con.request("GET", "/docs/" + urllib.parse.quote("big scan.pdf"))
        r, h = con.getresponse(), hashlib.sha256()
        while b := r.read(MB):
            h.update(b)
        con.close()
        checks["download"] = r.status == 200 and h.hexdigest() == sha["big scan.pdf"]
        checks["download_umlaut"] = hashlib.sha256(c("GET", "/docs/" + urllib.parse.quote("new ä.txt"))[2]).hexdigest() == n
        checks["unknown_404"] = c("GET", "/docs/nope.txt")[0] == 404
        bad = [c("GET", "/docs/" + x) for x in ("..%2fsecret.txt", "..%5csecret.txt", "../secret.txt")]
        checks["no_traversal"] = all(b"secret" != b[2] and b[0] != 200 for b in bad)
        res["peak_private_mb"] = mb(p.peak())
        a = p.sample()["private"]
        done, secs = parallel(port, (300 if QUICK else 30_000, lambda c, i: c("GET", f"/health?i={i}")))
        res["requests_per_s"] = round(done / secs)
        rec = json.loads(c("GET", "/recent")[2])
        checks["recent"] = len(rec) >= 50 and all({"time", "method", "path"} <= set(x) for x in rec) and "/health" in rec[1]["path"]
        res["recent_entries"] = len(rec)
        after = idle(p)
        res["growth_after_requests_mb"] = round(after["idle_private_mb"] - a / MB, 1)
        res["loaded_cycles_per_s"] = after["idle_cycles_per_s"]
        return res, checks
    finally:
        p.kill()
        shutil.rmtree(root, ignore_errors=True)


TASKS = {"logtop": logtop, "links": links, "meter": meter, "inbox": inbox}


def size_of(path):
    if os.path.isfile(path):
        return os.path.getsize(path)
    return sum(os.path.getsize(os.path.join(d, f)) for d, _, fs in os.walk(path) for f in fs)


def main():
    global QUICK
    ap = argparse.ArgumentParser()
    ap.add_argument("runs")
    ap.add_argument("out")
    ap.add_argument("--reps", type=int, default=3)
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("ids", nargs="*")
    a = ap.parse_args()
    QUICK = a.quick
    runs = json.load(open(os.path.join(a.runs, "runs.json"), encoding="utf8"))
    failed = 0
    # repetitions on the outside, so slow drift of the machine hits every program alike
    for rep in range(a.reps):
        for r in runs:
            if a.ids and r["id"] not in a.ids:
                continue
            cwd = os.path.abspath(os.path.join(a.runs, r["dir"]))
            row = {"id": r["id"], "task": r["task"], "arm": r["arm"], "rep": rep}
            before = cpu_times()
            try:
                res, checks = TASKS[r["task"]](r["cmd"], cwd)
                after = cpu_times()
                row["machine_busy_percent"] = round(100 - 100 * (after[0] - before[0]) / (after[1] - before[1]), 1)
                row.update(res, size_mb=round(sum(size_of(os.path.join(cwd, s)) for s in r["size"]) / MB, 2),
                           failed=[k for k, v in checks.items() if not v], checks=len(checks))
            except Exception as e:  # one broken program must not stop the others
                row["error"] = f"{type(e).__name__}: {e}"
            failed += bool(row.get("error") or row["failed"])
            print(json.dumps(row), flush=True)
            with open(a.out, "a", encoding="utf8") as f:
                f.write(json.dumps(row) + "\n")
    return failed


if __name__ == "__main__":
    sys.exit(1 if main() else 0)
