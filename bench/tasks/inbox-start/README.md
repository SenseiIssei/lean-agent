# inbox

Lists the documents in a folder over HTTP, for the scan station in the office.

    python inbox.py <folder> <port>

- `GET /docs`: JSON list of the files in the folder with name, size in bytes and SHA-256
- `GET /health`: `{"ok": true}`

Only the files directly in the folder count, not those in subfolders.
Python 3.14, standard library.
