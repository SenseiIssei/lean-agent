Build a small local link shortener called `links`.

Start: `links <data-dir> <port>`. It listens on `127.0.0.1:<port>`.

- `POST /links` with the JSON body `{"url": "https://example.com/a"}` answers `201` with
  `{"code": "x7Kp2a"}`. The code is yours to choose (letters and digits). A body without a
  valid http or https URL answers `400`.
- `GET /<code>` answers `302` with the URL in the `Location` header and counts one hit.
  An unknown code answers `404`.
- `GET /links/<code>` answers `200` with `{"url": "...", "hits": 3}`.
- Links and hits are stored in the data directory and are still there after the service was
  killed and started again. At most the last two seconds before the kill may be lost.

It runs all day on a developer's machine, with a few hundred thousand links over time.
