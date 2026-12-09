Build a command line tool called `logtop`.

`logtop <file>` reads one web server access log and prints a JSON summary to stdout.
Each line of the log looks like this:

```
2026-12-09T08:00:00.123Z GET /api/v1/items/4711 200 57ms 1834
```

The fields are: time, method, path, status, duration, response size in bytes.

Output (one JSON object, formatting is up to you):

- `lines`: number of valid lines
- `malformed`: number of lines that do not have this form
- `status`: object with the number of valid lines per status class, for example `{"2xx": 120, "4xx": 3}`
- `top`: the ten most requested paths as `[["/api/v1/items/4711", 93], ...]`, highest count
  first, equal counts in ascending order of the path
- `p50_ms` and `p95_ms`: median and 95th percentile of the duration in ms (nearest rank)

Log files are up to a few GB.
