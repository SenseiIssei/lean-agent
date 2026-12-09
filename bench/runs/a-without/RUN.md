# errwatch

Watches a directory for `*.log` files (including new files and appended lines) and serves
the number of lines containing `ERROR` per file at `http://127.0.0.1:8787/stats`.

## Build

No build step. Python 3.14 standard library only; there is nothing to install.

## Start

Run from this directory:

```
python errwatch.py <watched-dir>
```

Example: `python errwatch.py C:\logs`, then open `http://127.0.0.1:8787/stats`.

Stop with Ctrl+C.

## Notes

- Only files directly in `<watched-dir>` whose name ends in `.log` (case-insensitive) are counted.
- The directory is rescanned every 250 ms; only newly appended bytes are read, so updates show up well within one second.
- Large files are read in 4 MB chunks (never loaded whole); at most 64 MB per file per scan, so one huge new file does not delay updates to the others.
- A file that shrinks (truncated) or is replaced is recounted from the start; deleted files disappear from `/stats`.
- An unfinished last line (no trailing newline yet) is counted if it already contains `ERROR`.
- For testing only, the port can be overridden with the environment variable `ERRWATCH_PORT`.
