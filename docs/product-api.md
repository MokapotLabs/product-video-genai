# Product API

[Back to the README](../README.md)

The web server started by `serve` in any edition (`php bin/console serve`, `node bin/console.ts serve` or `python bin/console serve`) exposes the same small JSON API, three sample product fixtures, a single-page browser demo and byte-range media serving for generated outputs. Routing lives in [php/public/index.php](../php/public/index.php), [node/src/support/web.ts](../node/src/support/web.ts) and [python/product_video/support/web.py](../python/product_video/support/web.py) respectively.

## Endpoints

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/` | Serves the interactive browser demo ([web/demo.html](../web/demo.html)). |
| `GET` | `/health` | Health check returning `{"status":"ok"}` (`200`). |
| `GET` | `/sample.json` | Returns `fixtures/coffee-grinder.json`. |
| `GET` | `/samples/coffee-grinder.json` | Returns the coffee grinder fixture. |
| `GET` | `/samples/kiteboard.json` | Returns the kiteboard fixture. |
| `GET` | `/samples/padel-racket.json` | Returns the padel racket fixture. |
| `POST` | `/api/v1/videos/generate` | Validates product JSON and runs the seven-stage video pipeline. |
| `GET`, `HEAD` | `/output/{jobId}/{file}` | Streams a generated media or diagnostic artefact for a completed job. |

Allowed `{file}` names under `/output/{jobId}/` are:

- `video.mp4` (`video/mp4`)
- `slide-1.png`, `slide-2.png`, `slide-3.png` (`image/png`)
- `voiceover.wav` (`audio/wav`)
- `captions.srt`, `render.sh`, `telemetry.jsonl` (`text/plain; charset=utf-8`)
- `storyboard.json` (`application/json`)

## Request lifecycle and status codes

```mermaid
flowchart TD
    Req["POST /api/v1/videos/generate"] --> Method{"POST, application/json and body at most 16 KiB?"}
    Method -- "Wrong method" --> S405["405 Method Not Allowed"]
    Method -- "Wrong Content-Type" --> S415["415 Unsupported Media Type"]
    Method -- "Body exceeds 16 KiB" --> S413["413 Payload Too Large"]
    Method -- "Engine not started" --> S503["503 Service Unavailable"]
    Method -- "Valid HTTP request" --> Stage1["Stage 1: Ingest And Validate Product"]
    Stage1 -- "INVALID_PRODUCT" --> S422["422 Unprocessable Entity (status: invalid)"]
    Stage1 -- "ProductDetails" --> Pipeline["Stages 2 to 7 via tpf dev (including Tier-1 llm.query)"]
    Pipeline -- "Stage or runtime failure" --> S502["502 Bad Gateway (status: failed)"]
    Pipeline -- "FFmpeg succeeded" --> S200R["200 OK (status: rendered)"]
    Pipeline -- "FFmpeg unavailable or failed" --> S200S["200 OK (status: storyboard)"]
```

All JSON responses include `Cache-Control: no-store` and `X-Content-Type-Options: nosniff`.

## Submitting a product

Send `POST /api/v1/videos/generate` with `Content-Type: application/json` and a UTF-8 JSON object of at most **16 KiB** (16,384 bytes).

### Example request

```sh
curl -sS -X POST http://127.0.0.1:8080/api/v1/videos/generate \
  -H 'Content-Type: application/json' \
  --data @fixtures/coffee-grinder.json | jq .
```

Example payload (from [fixtures/coffee-grinder.json](../fixtures/coffee-grinder.json)):

```json
{
  "title": "Burr Coffee Grinder",
  "brand": "Meridian Coffee",
  "currency": "EUR",
  "price": "129.00",
  "originalPrice": "169.00",
  "rating": 4.7,
  "specs": [
    "40 grind settings",
    "40 mm steel burrs",
    "Low-retention chute",
    "Single-dose hopper"
  ],
  "frames": [
    { "label": "Grind fresh for every brew" },
    { "label": "Dial in your grind" },
    { "label": "The coffee bar" }
  ],
  "affiliateUrl": "https://example.com/products/meridian-burr-grinder?ref=demo"
}
```

### Field rules and limits

Every field below is enforced by the first pipeline stage (for example [IngestAndValidateProductStep.php](../php/src/Pipeline/IngestAndValidateProductStep.php) in the PHP edition) before any external connector runs. All three editions apply the same rules and return the same messages:

| Field | Required | Rules and limits |
| --- | --- | --- |
| `title` | Yes | Single-line non-empty string, up to 72 bytes after trimming, no control characters. |
| `brand` | Yes | Single-line non-empty string, up to 38 bytes after trimming, no control characters. |
| `currency` | Yes | Three-letter code (case-insensitive): `EUR`, `USD`, `GBP`, `CAD`, `AUD` or `CHF`. |
| `price` | Yes | Non-negative string or number with up to 7 integer digits and at most 2 decimal places (for example `"129.00"` or `129`). |
| `originalPrice` | No | Same format as `price`. Defaults to `price`. When greater than `price`, generates a rounded `SAVE N%` badge. |
| `rating` | Yes | Integer or float from `0` to `5` inclusive (formatted to one decimal place). |
| `specs` | Yes | JSON list of exactly **4** single-line strings, each up to 40 bytes after trimming. |
| `frames` | No | JSON list of exactly **3** objects, each with a `label` (up to 45 bytes) and an optional `imageUrl` (HTTPS URL, up to 2,048 bytes, no embedded credentials). If omitted, defaults to three frames labelled with `title`. |
| `affiliateUrl` | Yes | Valid `https://` URL, up to 2,048 bytes, no embedded username or password. |

Remote `imageUrl` downloads only occur when the URL’s host is explicitly listed in `IMAGE_HOST_ALLOWLIST` (see [Operating the demo](operations.md#configuring-drivers)). Otherwise, the demo falls back cleanly to bundled or generated product artwork.

## Response shapes

### Rendered MP4 (`200 OK`, `status: "rendered"`)

```json
{
  "jobId": "a1b2c3d4e5f60718293a4b5c6d7e8f90",
  "status": "rendered",
  "videoUrl": "/output/a1b2c3d4e5f60718293a4b5c6d7e8f90/video.mp4",
  "videoPath": "output/a1b2c3d4e5f60718293a4b5c6d7e8f90/video.mp4",
  "affiliateUrl": "https://example.com/products/meridian-burr-grinder?ref=demo",
  "warning": null,
  "storyboardUrl": "/output/a1b2c3d4e5f60718293a4b5c6d7e8f90/storyboard.json",
  "captionsUrl": "/output/a1b2c3d4e5f60718293a4b5c6d7e8f90/captions.srt",
  "renderCommandUrl": "/output/a1b2c3d4e5f60718293a4b5c6d7e8f90/render.sh",
  "audioUrl": "/output/a1b2c3d4e5f60718293a4b5c6d7e8f90/voiceover.wav",
  "telemetryUrl": "/output/a1b2c3d4e5f60718293a4b5c6d7e8f90/telemetry.jsonl",
  "executionId": "exec-...",
  "slides": [
    "/output/a1b2c3d4e5f60718293a4b5c6d7e8f90/slide-1.png",
    "/output/a1b2c3d4e5f60718293a4b5c6d7e8f90/slide-2.png",
    "/output/a1b2c3d4e5f60718293a4b5c6d7e8f90/slide-3.png"
  ],
  "telemetry": [
    {
      "stage": "IngestAndValidateProductStep",
      "status": "completed",
      "stepIndex": 0
    }
  ]
}
```

If an optional provider fell back during a successful render (for example, a model’s script output did not meet formatting rules and `ValidateShortScriptStep` fell back to the sample script, or ElevenLabs was unconfigured and the video used silent audio), `status` is still `"rendered"` and `warning` carries a combined human-readable explanation.

### Storyboard fallback (`200 OK`, `status: "storyboard"`)

When FFmpeg is unavailable, disabled (`FFMPEG_BIN=off`) or fails to finish encoding, the pipeline still returns `200 OK` with `status: "storyboard"`, `videoUrl: null` and `videoPath: null`. The response still includes working links to the three slides, `voiceover.wav`, `captions.srt`, `storyboard.json` and `render.sh`, plus a `warning` explaining why rendering fell back.

### Validation rejection (`422 Unprocessable Entity`, `status: "invalid"`)

```json
{
  "jobId": "a1b2c3d4e5f60718293a4b5c6d7e8f90",
  "status": "invalid",
  "error": "Provide four specs.",
  "telemetry": [
    {
      "stage": "IngestAndValidateProductStep",
      "status": "failed",
      "errorCode": "INVALID_PRODUCT",
      "warning": "Provide four specs."
    }
  ]
}
```

### Runtime or stage failure (`502 Bad Gateway`, `status: "failed"`)

If a connector stage fails unexpectedly or the local TPF runtime does not return a `SUCCEEDED` execution, the API returns `502` with `status: "failed"`, an `error` naming the last recorded stage (or directing you to `engine.log`), and any stage `telemetry` captured before failure.

## Streaming generated media

`/output/{jobId}/video.mp4` and the other output files support standard HTTP byte-range requests (`Accept-Ranges: bytes`), so browsers can scrub the video smoothly:

- A valid `Range: bytes=start-end` header returns `206 Partial Content` with `Content-Range` and `Content-Length`.
- An invalid or out-of-bounds range returns `416 Range Not Satisfiable` with `Content-Range: bytes */<size>`.
- `HEAD` returns the same headers without a response body.
