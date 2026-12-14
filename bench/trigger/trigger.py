"""Does an agent load the skill for the right requests? Stdlib only.

    python -I trigger.py prompt <description.txt> <answers.txt> > prompt.md
    python -I trigger.py score <answers.txt> [...]

"prompt" writes one prompt with a list of skills (lean-agent among them) and the requests from
requests.json in random order, and asks for the first three tool calls per request. It does not say
that skills are the point. "score" counts for how many requests lean-agent is among those calls.
This is a stand-in for real sessions: many requests at once, and nothing is really run.
"""
import json
import os
import random
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
OTHERS = {
    "code-review": "Review the current diff or a pull request for correctness bugs. Use before merging or when asked to review changes.",
    "debug": "Structured debugging session: reproduce, isolate, diagnose, fix. Use with an error message or stack trace, or when behavior diverges from what is expected.",
    "testing-strategy": "Design test strategies and test plans. Use for \"how should we test\", \"write tests for\", coverage and test architecture.",
    "documentation": "Write and maintain technical documentation. Use for READMEs, runbooks, API docs and onboarding guides.",
    "system-design": "Design systems, services and architectures. Use for API design, data modeling and service boundaries.",
    "dataviz": "Use whenever you are about to create a chart, plot or dashboard, in any medium.",
    "xlsx": "Use when a spreadsheet file is the primary input or output.",
    "simplify": "Review the changed code for reuse and simplification, then apply the fixes.",
}


def prompt(description, answers):
    with open(description, encoding="utf8") as f:
        skills = {**OTHERS, "lean-agent": " ".join(f.read().split())}
    with open(os.path.join(HERE, "requests.json"), encoding="utf8") as f:
        asks = list(json.load(f).items())
    random.Random(os.path.basename(answers)).shuffle(asks)
    print("For each request below, imagine a fresh coding session on Windows in the folder it describes.\n"
          "Write down the first three tool calls you would make, as you would really work.\n"
          "Do not run anything and do not explain. Ignore the skill list in your own context, in these\n"
          "sessions only the skills listed here are installed.\n\n"
          "Tools: Bash(command), Read(file), Grep(pattern), Glob(pattern), Edit(file), Write(file),\n"
          "WebSearch(query), Agent(task), Skill(name)\n\nSkills, loaded with Skill(name):\n")
    for n in sorted(skills):
        print(f"- {n}: {skills[n]}")
    print("\nRequests:\n")
    for k, a in asks:
        print(f"{k}: {a['ask']}")
    print(f"\nWrite the answers to `{os.path.abspath(answers)}`, one line per request, in this form:\n\n"
          "    r99: Glob(**/*.py) | Read(app.py) | Edit(app.py)\n\nThen reply only \"done\".")


def score(files):
    with open(os.path.join(HERE, "requests.json"), encoding="utf8") as f:
        asks = json.load(f)
    hits = dict.fromkeys(asks, 0)
    for name in files:
        with open(name, encoding="utf8") as f:
            got = dict(re.findall(r"^(r\d+): (.*)$", f.read(), re.M))
        assert got.keys() == asks.keys(), f"{name}: {sorted(asks.keys() ^ got.keys())}"
        loaded = {k for k, v in got.items() if "lean-agent" in v}
        for k in loaded:
            hits[k] += 1
        for want in (True, False):
            group = [k for k, a in asks.items() if a["load"] == want]
            print(f"{os.path.basename(name)}: {'should load' if want else 'should not'}: {len(loaded & set(group))} of {len(group)}")
    for k, n in hits.items():
        if n != (len(files) if asks[k]["load"] else 0):
            print(f"  {n} of {len(files)}, wanted {'all' if asks[k]['load'] else 'none'}: {asks[k]['ask'][:90]}")


if __name__ == "__main__":
    prompt(*sys.argv[2:]) if sys.argv[1] == "prompt" else score(sys.argv[2:])
