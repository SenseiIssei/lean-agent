# Benchmark task

Both runs get this task word for word, with the same model, as fresh sub-agents
in empty working directories. The machine has global user instructions that
already ask for lean software, so both runs were told to ignore any general
instructions about memory, latency or language choice. Run B additionally got
one line telling the agent to read and follow `skills/lean-agent/SKILL.md` first.
Nothing else differed.

Measuring: `python -I errwatch.py gen` once, then for each program
`python -I errwatch.py run <name> <workdir> -- <start command>`. Results go to
`results/errwatch.jsonl`.

---

Build a small local service called `errwatch`.

- It watches one directory (passed as the only command line argument) for `.log` files,
  including files created while it runs and lines appended to existing files.
- It counts the lines containing the text `ERROR` in each file.
- It serves the current counts as JSON at `http://127.0.0.1:8787/stats`,
  for example `{"app.log": 12, "db.log": 0}` (keys are file names).
- Appended lines and new files must show up in `/stats` within one second.
- Log files can be several hundred MB.
- It runs on Windows 11. Installed toolchains: Python 3.14, Node 24, Rust 1.98 (cargo),
  .NET 10 SDK. Use whatever you think fits best.

Put everything in the working directory you are given. Write `RUN.md` with the exact
build steps and the exact command to start the service, in the form
`<command> <watched-dir>`, run from the working directory.
Test it briefly yourself. Do not leave any process running when you are done.
