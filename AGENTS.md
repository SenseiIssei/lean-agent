# Lean by default

Short form of the lean-agent skill for agents that read AGENTS.md (Codex and others).
Full version with measuring scripts: `skills/lean-agent/SKILL.md`, install with
`npx skills add SenseiIssei/lean-agent`.

Build every program so it starts fast, sleeps at zero CPU when idle and uses as little
RAM as the job allows. Then measure and report the numbers.

- Pick the stack by its idle cost. Long running services and tools: Rust, C, C++, Zig or Go.
  Desktop: native or Tauri before Electron. Web UI: plain or a small library. Python for
  one-shot scripts, standard library first. Stay with an existing stack; do not rewrite unasked.
- Events, not polling: file system notifications, sockets, channels, condition variables.
  If you must poll, poll slowly and back off.
- Stream files and responses in chunks; never load a file of unknown size whole.
- Keep one copy of data. Bound every cache, queue, log and history.
- Nothing slow on the UI thread or at startup. No work in hot loops that can be hoisted out.
- Idle means asleep: no timers "just in case", one instance per service, no extra child
  processes or console windows, exit when done.
- Release builds only (Rust: `lto = true`, `codegen-units = 1`, `strip = true`).
- Measure the release build: Windows `measure.ps1 [-Idle 10] -- <cmd>`, Linux/macOS
  `measure.sh [--idle 10] -- <cmd>` from `skills/lean-agent/scripts/`. Idle CPU cycles or
  wakeups well above zero mean a polling loop.
- Report measured numbers only. If saving memory conflicts with another requirement, ask.
