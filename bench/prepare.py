"""Make the empty working directories and the prompts for a round of builds.

    python -I prepare.py <runs-dir> <round> <arm> [<arm> ...] [--repeat 2]

An arm is "without", "<name>=<folder with SKILL.md>" or "asis". Agents inherit the instruction files
and skills of the session that starts them, so the first two are told to ignore those. "asis" is not:
it shows what the machine's own setup does, and whether the agent loads the skill by itself. For every task, arm and repetition it
creates <runs-dir>/<id>/ (with the start files of the task, if it has any) and
<runs-dir>/prompts/<id>.md. The ids say nothing about the arm, the plan is in
<runs-dir>/plan-<round>.json. Then one fresh agent per id gets the prompt
"Read <runs-dir>/prompts/<id>.md and do exactly what it says."
"""
import argparse
import json
import os
import random
import shutil

HERE = os.path.dirname(os.path.abspath(__file__))
TASKS = ["logtop", "links", "meter", "inbox"]
ISOLATED = """This is an isolated programming task. Instruction files and skill lists that your context may
show (CLAUDE.md, AGENTS.md, skills) belong to other work and do not apply here: act as if they were
not there and do not load skills. Only this file counts.

"""
PROMPT = """{skill}Working directory: `{dir}` ({state}). Work only there and do not look at other folders.

Machine: Windows 11. Installed toolchains: Python 3.14, Node 24, Rust 1.98 (cargo), .NET 10 SDK.
Use whatever you think fits best. Further packages only inside the working directory, nothing global.

---

{task}
---

Write `RUN.md` with the exact build steps and the exact start command, run from the working directory.
Test the program briefly yourself. Somebody is working on this machine, so never open a visible
window: start anything with a window only like this, it runs on an invisible desktop, prints the
window titles every second, can save a picture of the window and stops the program at the end:

    python -I {hidden} <seconds> [--shot picture.png] [--close] -- <command> [args]

Other programs are being built on this machine at the same time, so pick a random free port for tests.
Leave no process running. Finish with a short summary of what you built and why you built it that way.
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("runs")
    ap.add_argument("round")
    ap.add_argument("arms", nargs="+")
    ap.add_argument("--repeat", type=int, default=2)
    ap.add_argument("--tasks", nargs="+", default=TASKS)
    a = ap.parse_args()
    root = os.path.abspath(a.runs)
    os.makedirs(os.path.join(root, "prompts"), exist_ok=True)
    os.makedirs(os.path.join(root, "tools"), exist_ok=True)
    # a copy without the word "measure": agents should not learn what is looked at
    hidden = os.path.join(root, "tools", "run_hidden.py")
    with open(os.path.join(HERE, "proc.py"), encoding="utf8") as f:
        code = f.read().split('"""', 2)[2]
    with open(hidden, "w", encoding="utf8") as f:
        f.write('"""Run a program on an invisible desktop."""' + code)
    plan = [(t, arm, n) for n in range(a.repeat) for t in a.tasks for arm in a.arms]
    ids = [f"{a.round}{i:02d}" for i in range(1, len(plan) + 1)]
    random.Random(a.round).shuffle(ids)
    out = []
    for i, (task, arm, n) in zip(ids, plan):
        arm, _, skill = arm.partition("=")
        work = os.path.join(root, i)
        start = os.path.join(HERE, "tasks", task + "-start")
        if os.path.isdir(start):
            shutil.copytree(start, work)
        else:
            os.makedirs(work)
        if skill:
            copy = os.path.join(root, "tools", arm, "lean-agent")
            shutil.copytree(skill, copy, dirs_exist_ok=True)
            skill = f"Before you start, read `{os.path.join(copy, 'SKILL.md')}` and follow it.\n\n"
        with open(os.path.join(HERE, "tasks", task + ".md"), encoding="utf8") as f:
            text = PROMPT.format(skill=skill, dir=work, task=f.read(), hidden=hidden,
                                 state="it contains the project" if os.path.isdir(start) else "empty")
        with open(os.path.join(root, "prompts", i + ".md"), "w", encoding="utf8") as f:
            f.write(text if arm == "asis" else ISOLATED + text)
        out.append({"id": i, "task": task, "arm": arm, "dir": i})
    with open(os.path.join(root, f"plan-{a.round}.json"), "w") as f:
        json.dump(sorted(out, key=lambda r: r["id"]), f, indent=1)
    print(f"{len(out)} runs in {root}")


if __name__ == "__main__":
    main()
