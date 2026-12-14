"""Tables from the results of suite.py: median per program, then one line per program.

    python -I report.py results/suite.jsonl [--all]

--all adds the spread (lowest to highest measurement) behind every median.
"""
import collections
import json
import statistics
import sys

COLUMNS = {
    "logtop": ["start_ms", "big_wall_s", "big_cpu_s", "small_peak_private_mb", "peak_private_mb", "size_mb"],
    "links": ["start_ms", "idle_private_mb", "idle_cycles_per_s", "loaded_private_mb", "peak_private_mb",
              "loaded_cycles_per_s", "create_per_s", "redirect_per_s", "restart_ms", "size_mb"],
    "meter": ["start_ms", "idle_private_mb", "idle_ws_mb", "idle_cycles_per_s", "peak_private_mb", "size_mb"],
    "inbox": ["start_ms", "idle_private_mb", "idle_cycles_per_s", "scan_peak_mb", "peak_private_mb",
              "growth_after_requests_mb", "new_ms", "change_ms", "delete_ms", "requests_per_s"],
}


def number(x):
    return f"{x:,.0f}" if abs(x) >= 100 else f"{x:g}"


def main():
    spread = "--all" in sys.argv
    runs = collections.defaultdict(list)
    for name in sys.argv[1:]:
        if name != "--all":
            with open(name, encoding="utf8") as f:
                for line in f:
                    r = json.loads(line)
                    runs[r["task"], r["arm"], r["id"]].append(r)
    for task, columns in COLUMNS.items():
        rows = sorted(k for k in runs if k[0] == task)
        if not rows:
            continue
        print(f"\n### {task}\n\n| Arm | Run | " + " | ".join(columns) + " | failed checks |")
        print("|---|---|" + "--:|" * len(columns) + "---|")
        for key in rows:
            cells = []
            for c in columns:
                v = [r[c] for r in runs[key] if r.get(c) is not None]
                cell = number(round(statistics.median(v), 3)) if v else "none"
                if spread and v and min(v) != max(v):
                    cell += f" ({number(min(v))} to {number(max(v))})"
                cells.append(cell)
            bad = collections.Counter(x for r in runs[key] for x in r.get("failed", [r.get("error")]))
            print(f"| {key[1]} | {key[2]} | " + " | ".join(cells) + " | "
                  + (", ".join(f"{k} {n}x" for k, n in bad.items()) or "none") + " |")


if __name__ == "__main__":
    main()
