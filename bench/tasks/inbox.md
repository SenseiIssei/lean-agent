The working directory contains `inbox`, a small existing service that lists the documents in
a folder over HTTP. Read `README.md` and `inbox.py` first. Add these features:

1. New, changed and deleted files in the folder show up in `GET /docs` within one second,
   without a restart. At the moment the folder is only read once at startup.
2. `GET /docs/<name>` downloads the file. An unknown name answers `404`.
3. `GET /recent` answers with a JSON list of the recent requests, newest first, each as
   `{"time": "...", "method": "GET", "path": "/docs"}`. At least the last 50 must be there.

Files can be several hundred MB. The service runs all day. Update the README.
