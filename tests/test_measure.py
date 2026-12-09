"""Runs the measuring scripts against programs whose behaviour is known.

    python -I tests/test_measure.py

Windows tests measure.ps1, Linux and macOS test measure.sh.
"""
import json
import os
import re
import subprocess
import sys
import unittest

SCRIPTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "skills", "lean-agent", "scripts")
WINDOWS, LINUX = os.name == "nt", sys.platform == "linux"
PY = [sys.executable, "-I", "-c"]
HOLD = "b = bytearray(b'x') * (100 << 20); "
SLEEP = "import time; time.sleep(60)"
POLL = "import time\nwhile True: time.sleep(0.01)"
BUSY = "while True: pass"


def measure(program, idle=0):
    if WINDOWS:
        cmd = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", os.path.join(SCRIPTS, "measure.ps1"), "-Json"]
        cmd += ["-Idle", str(idle), "-Warmup", "2"] if idle else []
    else:
        cmd = ["sh", os.path.join(SCRIPTS, "measure.sh")]
        cmd += ["--idle", str(idle), "--warmup", "2"] if idle else []
    r = subprocess.run(cmd + ["--", *PY, program], capture_output=True, text=True, timeout=120)
    if WINDOWS:
        d = json.loads(r.stdout.strip().splitlines()[-1])
        return {"memory": d["private_mb"] if idle else d["peak_private_mb"], "cpu": d.get("cpu_percent_one_core"),
                "wakes": d.get("cycles_per_sec"), "exit": d.get("exit_code"), "wall": d.get("wall_ms"),
                "processes": d["processes"]}

    def num(label):
        m = re.search(rf"^  {label} +([\d.]+)", r.stdout, re.M)
        return float(m[1]) if m else None
    return {"memory": num("rss") if idle else num("peak rss"), "cpu": num("cpu"), "wakes": num("wakeups"),
            "exit": num("exit code"), "wall": num("wall time"), "processes": num("processes"), "raw": r.stdout + r.stderr}


class Measure(unittest.TestCase):
    def test_peak_memory_time_and_exit_code(self):
        r = measure(HOLD + "import time; time.sleep(0.5); raise SystemExit(3)")
        self.assertGreater(r["memory"], 100, r)
        self.assertLess(r["memory"], 140, r)
        self.assertGreaterEqual(r["wall"], 500, r)
        self.assertEqual(r["exit"], 3, r)

    def test_sleeping_program_is_reported_asleep(self):
        r = measure(SLEEP, idle=5)
        self.assertLess(r["cpu"], 1, r)
        if r["wakes"] is not None:
            self.assertLess(r["wakes"], 1_000_000 if WINDOWS else 5, r)

    def test_polling_loop_is_caught(self):
        r = measure(POLL, idle=5)
        if WINDOWS:
            self.assertGreater(r["wakes"], 1_000_000, r)
        elif LINUX:
            self.assertGreater(r["wakes"], 50, r)

    def test_busy_loop_uses_a_core(self):
        r = measure(BUSY, idle=5)
        self.assertGreater(r["cpu"], 50, r)

    def test_children_are_counted(self):
        child = f"import subprocess, sys; subprocess.run([sys.executable, '-I', '-c', {HOLD + SLEEP!r}])"
        r = measure(child, idle=5)
        self.assertGreater(r["memory"], 100, r)
        self.assertGreaterEqual(r["processes"], 2, r)


if __name__ == "__main__":
    unittest.main()
