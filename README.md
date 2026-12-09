# lean-agent

**A skill that makes your coding agent write software that uses a fraction of the RAM, sleeps at zero CPU when idle, and proves it with numbers.**

Works with Claude Code, Codex, Cursor and every other agent that reads `SKILL.md`.

```bash
npx skills add SenseiIssei/lean-agent
```

## Same task, same model, with and without the skill

Two agent runs got the identical task ([bench/TASK.md](bench/TASK.md)): a small
Windows service that counts `ERROR` lines in a folder of log files, follows new
lines and new files, and serves the counts over HTTP. Logs can be hundreds of MB.
Run B had the skill installed. Nothing else differed. Both results were then
measured by the same harness ([bench/bench.py](bench/bench.py)) on a 280 MB log,
three runs each, median shown.

| Measured (median of 3 runs, Windows 11, 16 cores) | Without skill | With skill |
|---|--:|--:|
| Memory while idle (private bytes) | 15.5 MB | **0.9 MB** |
| Peak memory, including reading the 280 MB log | 27.6 MB | **0.9 MB** |
| CPU cycles per second while idle | 5,156,190 | **0** |
| From start to correct counts for the 280 MB log | 1.16 s | **0.08 s** |
| Appended lines and a new file visible in `/stats` | 62 ms | **12 ms** |
| Language chosen by the agent | Python, standard library | Rust, one small crate |

Every single run is in [bench/results.jsonl](bench/results.jsonl).
Rerun it yourself: `python -I bench/bench.py gen`, then `bench.py run` as shown in
the file.

What the agents chose, in their own words:

- **Without the skill:** Python with only the standard library, no build step. It
  rescans the folder every 250 ms and reads only new bytes, in 4 MB chunks.
  That is already a reasonable program: it streams and never loads a whole file.
- **With the skill:** Rust with one dependency (`memchr`), a release profile with
  LTO and strip, and a thread that blocks on Windows change notifications
  (`ReadDirectoryChangesW`), so nothing runs on a timer. It reads in 128 KB
  chunks through one reused buffer. It then ran the skill's measuring script on
  its own build and reported the numbers.

Both programs are correct and both are in [bench/runs](bench/runs). The point is
not that one is broken. An agent left alone picks what is familiar and stops when
it works. An agent with the skill picks what is cheap to run, then checks.

The honest costs: the skill run took longer (6 minutes instead of 3, about 40 %
more tokens), wrote more code (419 lines of Rust instead of 178 lines of
Python), needs a compiler, and its watcher is Windows only, which the task
allowed. One A/B pair is an example, not a study.

## What the skill does

It gives the agent one loop for every program it builds:

1. **Choose** the stack by its idle cost. The skill carries a table measured on a
   real machine: an idle Rust binary needs 0.7 MB, Python 5.6 MB, .NET 5.9 MB,
   Node 18.8 MB, Windows PowerShell 61.9 MB.
2. **Build** with a short list of rules: events instead of polling, streams
   instead of loading whole files, bounded caches, queues and logs, nothing slow
   at startup or on the UI thread, background work that really sleeps.
3. **Compile for release** with the right profile (Rust, C, C++, Go, .NET, Node, Python).
4. **Measure** with the bundled scripts.
5. **Report** measured numbers only, and fix what is over budget.

If your project already has a stack, the agent stays with it and applies the
rules inside it. It does not rewrite your Node app in Rust.

## The measuring scripts

The part agents usually skip is checking. The skill ships two small scripts and
tells the agent to run them after every release build.

**Windows** ([measure.ps1](skills/lean-agent/scripts/measure.ps1)): private bytes,
working set, CPU and CPU cycles per second, for the program and all its child
processes (it runs the program in a job object).

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File measure.ps1 -Idle 10 -- python -I poll.py
```
```
lean-agent measure (idle, Windows, 16 cores)
  idle window      10.1 s
  private bytes    5.9 MB (max 5.9 MB during window)
  working set      11.4 MB
  cpu              0.155 % of one core
  cpu cycles       7,162,743 per second (near 0 = really asleep)
  processes        1
  peak private     5.9 MB since start
```

`poll.py` is a loop that sleeps 10 ms at a time. 0.155 % CPU looks like nothing.
7 million cycles per second says the program never really sleeps, and on a laptop
that is battery. Windows counts CPU time in coarse ticks, so a short poll often
shows as 0 % in that column; the cycle counter catches it anyway. That is the
kind of thing the skill makes the agent look for.

**Linux and macOS** ([measure.sh](skills/lean-agent/scripts/measure.sh)): RSS,
private memory and wakeups per second on Linux, RSS and CPU on macOS. Plain `sh`,
no dependencies.

```bash
sh measure.sh --idle 10 -- ./target/release/server
sh measure.sh -- ./target/release/tool big.log     # one-shot: wall time, CPU, peak RSS
```

## Install

**Any agent, one line** (uses [skills](https://github.com/vercel-labs/skills),
asks which agents to install for):

```bash
npx skills add SenseiIssei/lean-agent
```

**Claude Code by hand:**

```bash
git clone https://github.com/SenseiIssei/lean-agent ~/lean-agent
cp -r ~/lean-agent/skills/lean-agent ~/.claude/skills/
```

**Codex and other agents that read `AGENTS.md`:** copy
[AGENTS.md](AGENTS.md) into your project (or add its contents to yours). It is
the short form of the skill.

**Cursor rule without the installer:** copy
[.cursor/rules/lean-agent.mdc](.cursor/rules/lean-agent.mdc) into your
project's `.cursor/rules/`.

## Repository layout

```
skills/lean-agent/SKILL.md            the skill
skills/lean-agent/scripts/measure.ps1 Windows measuring script
skills/lean-agent/scripts/measure.sh  Linux and macOS measuring script
AGENTS.md                             short form for Codex and others
.cursor/rules/lean-agent.mdc          short form as a Cursor rule
bench/                                the A/B test above: task, harness, both programs, raw results
```

The Windows script and the Linux path of `measure.sh` are tested. The macOS path
of `measure.sh` uses `/usr/bin/time -l` and `ps` and has not been run on a Mac
yet; reports welcome.

## Related

[Sensei](https://github.com/SenseiIssei/Sensei) does the same for your agent's
context: it shrinks test runs, build output and logs by 60 to 97 % before the
model reads them, and plugs into Claude Code, Codex or Cursor as an MCP server in
one line.

## License

MIT

If lean-agent saved you RAM, a coffee is welcome: [ko-fi.com/senseiissei](https://ko-fi.com/senseiissei)
