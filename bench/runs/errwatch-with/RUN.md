# errwatch

Counts the lines containing `ERROR` in every `*.log` file of one directory (new files
and appended lines included) and serves the counts at `http://127.0.0.1:8787/stats`,
e.g. `{"app.log": 12, "db.log": 0}`.

## Build

Requires Rust (cargo). Run from this directory:

```
cargo build --release
```

The binary is `target\release\errwatch.exe` (single file, about 200 KB, only dependency: `memchr`).

## Start

Run from this directory:

```
target\release\errwatch.exe <watched-dir>
```

Example: `target\release\errwatch.exe C:\logs`, then open `http://127.0.0.1:8787/stats`.
Stop it with Ctrl+C.

Notes:
- Only the top level of the directory is watched; files ending in `.log` (any case) count.
- A last line without a trailing newline is counted too.
- Deleted files disappear from `/stats`; a truncated or replaced file is counted again from the start.
- For testing only, the environment variable `ERRWATCH_PORT` overrides the port (default 8787).
- Unit test: `cargo test`.
