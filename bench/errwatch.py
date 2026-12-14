"""Benchmark harness for the errwatch task (see tasks/errwatch.md). Windows only, stdlib only.

    python -I errwatch.py gen                      # writes data/big.log once (about 300 MB)
    python -I errwatch.py run <name> <workdir> -- <start command without the watched dir>

For each run: copy big.log into a fresh watch dir, start the service, wait until
/stats shows the right count (scan time), measure 20 s of idle with measure.ps1,
append lines and add a new file, wait until /stats is right again (update latency),
read peak private bytes, stop the service. Results are appended to results/errwatch.jsonl.
"""
import json, os, shutil, subprocess, sys, tempfile, time, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
BIG = os.path.join(DATA, "big.log")
MEASURE = os.path.join(HERE, "..", "skills", "lean-agent", "scripts", "measure.ps1")
URL = "http://127.0.0.1:8787/stats"
LINES = 3_000_000


def line(i):
    level = "ERROR" if i % 37 == 0 else ("WARN " if i % 11 == 0 else "INFO ")
    return (f"2026-12-09T08:{(i // 60000) % 60:02d}:{(i // 1000) % 60:02d}.{i % 1000:03d}Z {level} "
            f"svc-{i % 17:02d} request id={i:08d} path=/api/v1/items/{(i * 7919) % 100000} took={i % 250}ms\n")


def gen():
    os.makedirs(DATA, exist_ok=True)
    n = 0
    with open(BIG, "w", newline="\n", buffering=1 << 20) as f:
        for i in range(LINES):
            s = line(i)
            n += "ERROR" in s
            f.write(s)
    with open(BIG + ".count", "w") as f:
        f.write(str(n))
    print(f"{BIG}: {os.path.getsize(BIG) / 1e6:.0f} MB, {n} ERROR lines")


def stats():
    try:
        with urllib.request.urlopen(URL, timeout=1) as r:
            return json.loads(r.read())
    except Exception:
        return None


def wait_for(cond, limit):
    t0 = time.perf_counter()
    while time.perf_counter() - t0 < limit:
        s = stats()
        if s is not None and cond(s):
            return time.perf_counter() - t0
        time.sleep(0.01)
    return None


def measure_attach(pid, secs):
    out = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", MEASURE,
                          "-Json", "-Id", str(pid), "-Idle", str(secs)], capture_output=True, text=True)
    return json.loads(out.stdout.strip().splitlines()[-1])


def run(name, workdir, cmd):
    expected = int(open(BIG + ".count").read())
    watch = tempfile.mkdtemp(prefix="errwatch-")
    shutil.copyfile(BIG, os.path.join(watch, "big.log"))
    log = open(os.path.join(HERE, f"{name}.service.log"), "w")
    t0 = time.perf_counter()
    proc = subprocess.Popen(cmd + [watch], cwd=workdir, stdout=log, stderr=subprocess.STDOUT,
                            creationflags=subprocess.CREATE_NEW_PROCESS_GROUP)
    res = {"name": name, "cmd": " ".join(cmd)}
    try:
        ok = wait_for(lambda s: s.get("big.log") == expected, 300)
        res["scan_s"] = round(time.perf_counter() - t0, 2) if ok is not None else None
        time.sleep(3)
        idle = measure_attach(proc.pid, 20)
        res.update(idle_private_mb=idle["private_mb"], idle_working_set_mb=idle["working_set_mb"],
                   idle_cpu_percent=idle["cpu_percent_one_core"], idle_cycles_per_sec=idle["cycles_per_sec"])
        # append 50,000 lines to big.log and create a new file
        add = [line(LINES + i) for i in range(50_000)]
        add_err = sum("ERROR" in s for s in add)
        with open(os.path.join(watch, "big.log"), "a", newline="\n") as f:
            f.write("".join(add))
        with open(os.path.join(watch, "new.log"), "w", newline="\n") as f:
            f.write("".join(line(i * 37) for i in range(10)))
        t1 = time.perf_counter()
        lat = wait_for(lambda s: s.get("big.log") == expected + add_err and s.get("new.log") == 10, 30)
        res["update_ms"] = round(lat * 1000) if lat is not None else None
        end = measure_attach(proc.pid, 1)
        res["peak_private_mb"] = end["peak_private_mb"]
        res["final_ok"] = stats() == {"big.log": expected + add_err, "new.log": 10} or stats()
    finally:
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True)
        log.close()
        time.sleep(1)
        shutil.rmtree(watch, ignore_errors=True)
    print(json.dumps(res))
    with open(os.path.join(HERE, "results", "errwatch.jsonl"), "a") as f:
        f.write(json.dumps(res) + "\n")


if __name__ == "__main__":
    if sys.argv[1] == "gen":
        gen()
    elif sys.argv[1] == "run":
        i = sys.argv.index("--")
        run(sys.argv[2], sys.argv[3], sys.argv[i + 1:])
