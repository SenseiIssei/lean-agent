---
name: lean-agent
description: Build software that starts fast, sleeps at zero CPU when idle and uses as little RAM as the job allows, then prove it with measured numbers. Use whenever you write, change or review an app, service, daemon, CLI, script, desktop or web UI, especially when picking a language or framework, adding a background worker, file watcher, timer, cache, queue or log, setting up a release build, or when the user mentions memory, RAM, latency, startup time, idle CPU, battery or bloat.
---

# lean-agent

Every program you write should do its job with the least memory and the shortest
path from input to result. Not as a final polish step: as the default for every
decision, from the first choice of language to the release build. Then measure,
because a guess about memory is usually wrong.

## The loop

1. **Choose** the stack by its baseline cost (table below).
2. **Build** with the rules in this file.
3. **Compile for release** with the profile for that language.
4. **Measure** with `scripts/measure.ps1` (Windows) or `scripts/measure.sh` (Linux, macOS).
5. **Report** the numbers. If something is above budget, find the cause and fix it, or say why it has to be that way.

If the project already has a stack, stay with it and apply the rules inside it.
Do not rewrite a codebase in another language unless asked. If saving memory
conflicts with another requirement, ask the user instead of quietly taking more.

## 1. Choose by baseline cost

Idle cost of a program that does nothing, measured with `scripts/measure.ps1`
(Windows 11, private bytes = memory only this process uses):

| Runtime (idle, no work)                    | Private bytes | Working set |
|--------------------------------------------|--------------:|------------:|
| Rust, release with LTO and strip           |        0.7 MB |      4.7 MB |
| Python 3.14 (`-I`, stdlib only)            |        5.6 MB |     11.4 MB |
| .NET 10 console, Release                   |        5.9 MB |     23.0 MB |
| Node 24                                    |       18.8 MB |     48.7 MB |
| Windows PowerShell 5.1                     |       61.9 MB |     72.3 MB |

Electron ships a whole Chromium with several processes on top of Node, so its
floor is a multiple of the Node row. Measure your own stack once and you know
what it costs before you write the first feature.

- Long running services, tray apps, watchers, daemons: Rust, C, C++, Zig or Go.
- Desktop UI: native toolkit or Tauri with a small frontend before Electron.
- Web UI: plain HTML, CSS and JS, or a small library (Preact, Svelte, Solid, htmx). No framework or UI kit for a form and three buttons.
- Python is fine for one-shot scripts and glue. Use the standard library first; do not import pandas to sum a CSV column or requests for one GET.
- Every dependency costs startup time, memory and binary size. Before adding one, check what it pulls in (`cargo tree`, `npm ls`, `pip show`). Turn off default features you do not use.

## 2. Build: latency

- **Events, not polling.** Block on the thing that changes: file system notifications (inotify, FSEvents, ReadDirectoryChangesW, via `notify`, `watchdog`, `chokidar` or `fs.watch`), sockets, pipes, OS signals, condition variables, channels. A loop with `sleep(0.1)` costs wakeups forever and still adds up to 100 ms delay.
- If you really must poll (a remote API without push), pick the interval from how fast the data changes, and back off while nothing changes.
- Never do slow work on the UI or input thread. Move it to a worker and keep the hot path short.
- Nothing slow at startup: no network calls, no scanning, no loading of things the first screen does not need. Load lazily.
- In loops that run per item or per frame: no allocation you can hoist out, no logging, no regex compilation, no repeated lookups. Reuse buffers.
- Batch small writes; use buffered I/O.

## 3. Build: memory

- **Stream, do not slurp.** Read files, HTTP bodies and query results in chunks or lines. Never load a file whose size you do not control into memory as a whole (`read()`, `readFileSync`, `fs::read_to_string`, `File.ReadAllText`).
- Iterate instead of building lists you only walk once (generators, iterators, cursors).
- Keep one copy. Borrow, slice or move instead of cloning; do not hold the raw bytes, the decoded string and the parsed object at the same time.
- **Bound everything that grows**: caches (LRU with a size limit), queues and channels (bounded, with backpressure), logs (size limit plus rotation), histories, undo stacks, retry lists, maps keyed by user input.
- Load images at the size they are shown, not at full resolution. Unload models, large buffers and decoded media when they are not needed.
- Compact data: numbers instead of strings, arrays of plain structs instead of object graphs, ids instead of copies.

## 4. Build: background behaviour

- When there is nothing to do, the process sleeps: blocked on an event, zero wakeups. No timers that fire "just in case".
- One instance per service (lock file, named mutex or socket).
- No extra child processes, hidden WebViews or console windows. On Windows, GUI and tray apps use the windows subsystem (`#![windows_subsystem = "windows"]`, `CREATE_NO_WINDOW` for helpers).
- A tool that has finished exits.

## 5. Release profiles

Measure the release build, never the debug build.

- **Rust** (`Cargo.toml`):
  ```toml
  [profile.release]
  opt-level = 3
  lto = true
  codegen-units = 1
  panic = "abort"   # only if nothing relies on unwinding
  strip = true
  ```
- **C, C++**: `-O2` or `-O3`, `-flto`, `-DNDEBUG`, strip symbols (`-s`); MSVC `/O2 /GL /LTCG`.
- **Go**: `go build -trimpath -ldflags "-s -w"`; set `GOMEMLIMIT` for services.
- **.NET**: `-c Release`, consider `PublishAot` or `PublishTrimmed`, `InvariantGlobalization` if no culture data is needed, `ServerGarbageCollector=false` for small services.
- **Node**: `NODE_ENV=production`, bundle and minify the frontend, ship no dev dependencies.
- **Python**: no debug flags, start with `-I` when the script needs no user site-packages, import heavy modules inside the function that needs them.

## 6. Measure, do not guess

The scripts are in `scripts/` next to this file. Build in release mode first.

**Windows** (Private Bytes, working set, CPU, CPU cycles per second; counts child processes):
```
powershell -NoProfile -ExecutionPolicy Bypass -File <skill>/scripts/measure.ps1 -- <command> [args]
powershell -NoProfile -ExecutionPolicy Bypass -File <skill>/scripts/measure.ps1 -Idle 10 -Warmup 3 -- <command> [args]
powershell -NoProfile -ExecutionPolicy Bypass -File <skill>/scripts/measure.ps1 -Id <pid> -Idle 10
```
**Linux, macOS** (RSS, private memory on Linux, CPU, wakeups per second on Linux):
```
sh <skill>/scripts/measure.sh -- <command> [args]
sh <skill>/scripts/measure.sh --idle 10 --warmup 3 -- <command> [args]
sh <skill>/scripts/measure.sh --pid <pid> --idle 10
```

- Without `-Idle`/`--idle`: one-shot, runs the command to the end and prints wall time, CPU time and peak memory. Use it for CLIs and for a service processing a real sized input.
- With `-Idle N`: for anything that keeps running. It waits for the warmup, watches N seconds of doing nothing, then stops the program. Add `-ReadyUrl http://127.0.0.1:PORT/` (Windows) to also get the startup time of a server.
- **Idle means asleep**: CPU near 0 % and CPU cycles (Windows) or wakeups (Linux) near 0 per second. Many cycles or wakeups with 0 % CPU means a polling loop or a timer. Find it.
- Test with input of realistic size, e.g. a 500 MB log, not a 2 KB sample. Memory that grows with input size means something is not streamed.
- When you optimize, measure before and after and keep the change only if the numbers improve.

Rough budgets for a sanity check (private bytes):

| Kind of program                            | Idle            | While working            |
|--------------------------------------------|-----------------|--------------------------|
| Native CLI or service (Rust, C, C++, Go)   | under 5 MB      | flat, independent of input size |
| Python or .NET tool                        | under 20 MB     | flat, independent of input size |
| Node service                               | under 40 MB     | flat, independent of input size |
| Desktop app with WebView (Tauri)           | under 80 MB in total, including WebView processes |  |

## 7. Report

End your work with the measured numbers and how you got them, for example:

> Measured on Windows 11, release build: idle 1.2 MB private bytes, 0 % CPU, 0 cycles/s over 10 s; processing a 500 MB log peaks at 3.1 MB and takes 0.9 s.

Never write a number you did not measure. If you could not measure (no toolchain, no access), say so.

## Do not

- Do not trade correctness, security or readability for savings nobody can measure.
- Do not micro-optimize code that runs once. Spend the effort where time or memory goes: in loops, at startup, in what stays resident.
- Do not add a cache without a limit, a queue without a bound, or a log without rotation.
