<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/banner-dark.svg">
  <img src="assets/banner-light.svg" width="100%" alt="lean-agent: your coding agent builds software that needs little RAM, sleeps at zero CPU when idle, and proves it with numbers">
</picture>

<p align="center">
  <a href="#install"><img src="https://img.shields.io/badge/install-npx%20skills%20add-24344f?style=flat-square" alt="Install with npx skills add"></a>
  <a href="#supported-agents"><img src="https://img.shields.io/badge/agents-Claude%20Code%20%C2%B7%20Codex%20%C2%B7%20Cursor-2b4a78?style=flat-square" alt="Claude Code, Codex, Cursor"></a>
  <a href="bench/results/errwatch.jsonl"><img src="https://img.shields.io/badge/idle-0.9%20MB%20%C2%B7%200%20cycles%2Fs-e5533f?style=flat-square" alt="Measured idle: 0.9 MB, 0 cycles per second"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-6f6553?style=flat-square" alt="MIT license"></a>
</p>

**A skill that makes your coding agent pick a cheap stack, build it lean, and measure
the result before it tells you it is done.**

I build every tool I use so that it starts fast and sleeps when there is nothing to
do. lean-agent is that habit written down for coding agents, plus two small scripts
that check it.

## Install

```bash
npx skills add SenseiIssei/lean-agent
```

One line for Claude Code, Codex, Cursor and the other agents that read `SKILL.md`. It
asks which agents to install for. Other ways are under [Supported agents](#supported-agents).

## Same task, with and without the skill

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/compare-dark.svg">
  <img src="assets/compare-light.svg" width="100%" alt="Without the skill: Python, 15.5 MB idle, 27.6 MB peak, 5,156,190 CPU cycles per second idle. With the skill: Rust, 0.9 MB idle, 0.9 MB peak, 0 cycles per second.">
</picture>

Two agent runs got the identical task ([bench/tasks/errwatch.md](bench/tasks/errwatch.md)): a small
Windows service that counts `ERROR` lines in a folder of log files, follows new lines
and new files, and serves the counts over HTTP. Logs can be hundreds of MB. Run B had
the skill installed. Nothing else differed. The same harness
([bench/errwatch.py](bench/errwatch.py)) measured both on a 280 MB log, three runs each.

| Median of 3 runs, Windows 11, 16 cores | Without skill | With skill |
|---|--:|--:|
| Memory while idle (private bytes) | 15.5 MB | **0.9 MB** |
| Peak memory, including reading the 280 MB log | 27.6 MB | **0.9 MB** |
| CPU cycles per second while idle | 5,156,190 | **0** |
| From start to correct counts for the 280 MB log | 1.16 s | **0.08 s** |
| Appended lines and a new file visible in `/stats` | 62 ms | **12 ms** |
| Language chosen by the agent | Python, standard library | Rust, one small crate |

Every run is in [bench/results/errwatch.jsonl](bench/results/errwatch.jsonl). To rerun it:
`python -I bench/errwatch.py gen`, then `errwatch.py run` as shown in the file.

- **Without the skill** the agent chose Python with only the standard library. It
  rescans the folder every 250 ms and reads only new bytes, in 4 MB chunks. That is
  already a reasonable program: it streams and never loads a whole file.
- **With the skill** it chose Rust with one dependency (`memchr`), a release profile
  with LTO and strip, and a thread that blocks on Windows change notifications
  (`ReadDirectoryChangesW`), so nothing runs on a timer. It reads in 128 KB chunks
  through one reused buffer, then ran the measuring script on its own build and
  reported the numbers.

Both programs are correct and both are in [bench/runs](bench/runs). An agent left
alone picks what is familiar and stops when it works. With the skill it picks what is
cheap to run, then checks.

What it cost: the skill run took 6 minutes instead of 3 and about 40 % more tokens,
wrote 419 lines of Rust instead of 178 lines of Python, needs a compiler, and its
watcher is Windows only, which the task allowed. One A/B pair is an example, not a
study.

## What the skill does

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/loop-dark.svg">
  <img src="assets/loop-light.svg" width="100%" alt="Choose, build, release, measure, report. Over budget: fix it and measure again.">
</picture>

1. **Choose** the stack by its idle cost. The skill carries a table measured on a real
   machine: an idle Rust binary needs 0.7 MB, Python 5.6 MB, .NET 5.9 MB, Node 18.8 MB,
   Windows PowerShell 61.9 MB.
2. **Build** with a short list of rules: events instead of polling, streams instead of
   loading whole files, bounded caches, queues and logs, nothing slow at startup or on
   the UI thread, background work that really sleeps.
3. **Release** with the right profile for Rust, C, C++, Go, .NET, Node or Python.
4. **Measure** with the bundled scripts.
5. **Report** measured numbers only, and fix what is over budget.

If your project already has a stack, the agent stays with it and applies the rules
inside it. It does not rewrite your Node app in Rust.

## Measure it yourself

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/terminal-dark.svg">
  <img src="assets/terminal-light.svg" width="100%" alt="Terminal: npx skills add SenseiIssei/lean-agent, then measure.ps1 on the release build reports 0.9 MB private bytes and 0 CPU cycles per second while idle.">
</picture>

The part agents usually skip is checking, so the skill ships two small scripts and
tells the agent to run them after every release build. You can run them on anything.

**Windows**, [measure.ps1](skills/lean-agent/scripts/measure.ps1): private bytes,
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
7 million cycles per second says the program never really sleeps, and on a laptop that
is battery. Windows counts CPU time in coarse ticks, so a short poll often shows as 0 %
in that column; the cycle counter catches it anyway.

**Linux and macOS**, [measure.sh](skills/lean-agent/scripts/measure.sh): RSS, private
memory and wakeups per second on Linux, RSS and CPU on macOS. Plain `sh`, no
dependencies.

```bash
sh measure.sh --idle 10 -- ./target/release/server
sh measure.sh -- ./target/release/tool big.log     # one-shot: wall time, CPU, peak RSS
```

The Windows script and the Linux path of `measure.sh` are tested. The macOS path uses
`/usr/bin/time -l` and `ps` and has not run on a Mac yet; reports are welcome.

## Supported agents

| Agent | How |
|---|---|
| Claude Code | `npx skills add SenseiIssei/lean-agent`, or copy `skills/lean-agent` into `~/.claude/skills/` |
| Codex | `npx skills add`, or copy [AGENTS.md](AGENTS.md) into your project (or add its contents to yours) |
| Cursor | `npx skills add`, or copy [.cursor/rules/lean-agent.mdc](.cursor/rules/lean-agent.mdc) into `.cursor/rules/` |
| Others | Any agent that reads `SKILL.md` or `AGENTS.md`. `npx skills add` lists the ones it knows. |

Claude Code by hand:

```bash
git clone https://github.com/SenseiIssei/lean-agent ~/lean-agent
cp -r ~/lean-agent/skills/lean-agent ~/.claude/skills/
```

## Repository layout

```
skills/lean-agent/SKILL.md            the skill
skills/lean-agent/scripts/measure.ps1 Windows measuring script
skills/lean-agent/scripts/measure.sh  Linux and macOS measuring script
AGENTS.md                             short form for Codex and others
.cursor/rules/lean-agent.mdc          short form as a Cursor rule
bench/                                the A/B test: task, harness, both programs, raw results
assets/                               the pictures in this README, drawn by assets/draw.py
```

## Related

[Sensei](https://github.com/SenseiIssei/Sensei) does the same for your agent's context:
it shrinks test runs, build output and logs by 60 to 97 % before the model reads them,
and plugs into Claude Code, Codex or Cursor as an MCP server in one line.

## License

MIT

<p align="center"><sub>If lean-agent saved you some RAM, a coffee keeps the next tool coming: <a href="https://ko-fi.com/senseiissei">ko-fi.com/senseiissei</a></sub></p>
