# Operating the demo

[Back to the README](../README.md)

This page covers local prerequisites, driver configuration, single-container deployment (Docker and Render), verifying changes and diagnosing a job from its output artefacts.

## Local prerequisites

| Requirement | Why it is needed |
| --- | --- |
| PHP 8.3+ (64-bit) with `curl` and `gd` (FreeType, JPEG, PNG, WebP) | Runs the web server, CLI, generated function/connector hosts and slide artwork. `pcntl` is optional locally and enables clean `SIGINT`/`SIGTERM` shutdown. |
| `tpf` CLI | Compiles [pipeline.yaml](../pipeline.yaml) into PHP types/hosts (`tpf generate`) and runs the local pipeline runtime with built-in Tier-1 `llm.query` (`tpf dev`). |
| FFmpeg (`libx264`, `drawtext`) and `ffprobe` | Encodes 1080 × 1920 MP4 videos and decodes ElevenLabs narration clips. Optional if you only want storyboard bundles, though `ffprobe` is used by `demo:verify` when FFmpeg is present. |
| Python 3 | Optional; used only to run the signed protocol and Tier-1 `llm.query` check (`tools/verify-connectors.py`). |

Note what is **not** on that list: no Java JDK, no Maven, no Redis or RabbitMQ, and no local Kubernetes cluster.

## Configuring drivers

Copy `.env.example` to `.env` for local runs. In Docker or Render, supply the same keys as container environment variables.

| Variable | Default | Options and behaviour |
| --- | --- | --- |
| `LLM_DRIVER` | `ollama` | `ollama`, `openai`, `anthropic` or `mock`. Executed directly by TPF’s built-in Tier-1 `llm.query` connector (`script-llm` in `pipeline.yaml`). In `mock` mode, [Runtime.php](../src/Support/Runtime.php) starts a loopback OpenAI-compatible mock server (`bin/mock-llm-server`) so offline runs still exercise the real Tier-1 wire path. |
| `OLLAMA_BASE_URL` | `http://127.0.0.1:11434` | Local Ollama endpoint when `LLM_DRIVER=ollama`. |
| `OLLAMA_MODEL` | `gemma4:12b-it-qat` | Ollama model name. |
| `OPENAI_BASE_URL` | `https://api.openai.com/v1` | OpenAI-compatible chat completions base URL when `LLM_DRIVER=openai`. |
| `OPENAI_API_KEY` | *(empty)* | Passed to `tpf dev` as host-only `--connector-secret llm-api-key=...` when `LLM_DRIVER=openai`. Never leaves TPF and never enters either PHP process. |
| `OPENAI_MODEL` | `gpt-4.1-mini` | Model name sent to `OPENAI_BASE_URL`. |
| `ANTHROPIC_BASE_URL` | `https://api.anthropic.com/v1` | Anthropic Messages API base URL when `LLM_DRIVER=anthropic`. |
| `ANTHROPIC_API_KEY` | *(empty)* | Passed to `tpf dev` as host-only `--connector-secret llm-api-key=...` when `LLM_DRIVER=anthropic`. Never leaves TPF and never enters either PHP process. |
| `ANTHROPIC_MODEL` | `claude-sonnet-4-5` | Claude model name sent to `ANTHROPIC_BASE_URL`. |
| `TTS_DRIVER` | `elevenlabs` | `elevenlabs` or `wav`. If `elevenlabs` is selected without a key, without FFmpeg or when a request fails, [SynthesizeVoiceoverCommand.php](../src/Connector/SynthesizeVoiceoverCommand.php) falls back to silent WAV audio (`silent-wav`) with default `[3000, 8000, 4000]` ms beat timings and attaches a warning. |
| `ELEVENLABS_API_KEY` | *(empty)* | Passed to `tpf dev` as a scoped `--connector-secret` (`elevenlabs-api-key`) only when `TTS_DRIVER=elevenlabs`. Never exposed to the pure PHP function host. |
| `ELEVENLABS_VOICE_ID` | `21m00Tcm4TlvDq8ikWAM` | ElevenLabs voice ID. |
| `ELEVENLABS_MODEL` | `eleven_v4` | ElevenLabs synthesis model. Generated clips are cached locally under `storage/cache/tts/` to avoid paying twice for identical narration lines. |
| `IMAGE_HOST_ALLOWLIST` | *(empty)* | Comma-separated HTTPS hostnames allowed for remote `frames[].imageUrl` downloads. When empty, the demo uses bundled/generated slides. Allowed hosts are still restricted to port 443, public global IP addresses, 5 MB max size, 12 megapixels max and JPEG/PNG/WebP formats ([ProductImageQuery.php](../src/Connector/ProductImageQuery.php)). |
| `FFMPEG_BIN` | `ffmpeg` | Path to FFmpeg, or set `FFMPEG_BIN=off` to exercise the storyboard fallback path on purpose. |
| `FFPROBE_BIN` | `ffprobe` | Path to `ffprobe` used by `demo:verify`. |
| `FONT_PATH` / `DISPLAY_FONT_PATH` | System DejaVu fonts | Optional overrides for caption and headline TrueType fonts. |
| `PORT` | `8080` | Port used by `php bin/console serve` when no `host:port` argument is given. |
| `PHP_CLI_SERVER_WORKERS` | `2` (in Docker) | Number of PHP built-in server workers handling HTTP requests. |

## Deploying with Docker or Render

The repository ships a single zero-JVM [Dockerfile](../Dockerfile) and a ready-to-use [render.yaml](../render.yaml). There are no sidecar containers, Ingress rules or cluster manifests to maintain.

At image build time, the Dockerfile:

1. Downloads the checksum-verified native `tpf` binary for `linux-x86_64` or `linux-aarch_64`.
2. Installs PHP 8.3 CLI, `gd`, `pcntl`, `curl`, FFmpeg, DejaVu fonts and `tini`.
3. Runs `tpf generate --lang php -p pipeline.yaml -o generated` and `php tools/verify-narration.php` during the build.
4. Drops privileges to `www-data` and starts `php bin/console serve 0.0.0.0:${PORT}` under `tini`.

```mermaid
flowchart LR
    Client["Browser or API caller"] -->|"HTTPS on PORT 8080"| Web["PHP web server (/health and /api/v1/videos/generate)"]
    subgraph Container["Inside one zero-JVM container (Render or Docker)"]
        Web --> TPF["tpf dev runtime + Tier-1 llm.query (loopback)"]
        TPF --> Fn["PHP function host (loopback)"]
        TPF --> Conn["PHP media connector host and FFmpeg (loopback)"]
    end
```

### Build and run locally with Docker

```sh
docker build -t product-video-genai .
docker run --rm -p 8080:8080 \
  -e LLM_DRIVER=mock \
  -e TTS_DRIVER=wav \
  product-video-genai
```

To pin a specific `tpf` CLI release at build time, pass `--build-arg TPF_CLI_VERSION=v<version>`.

### Deploy on Render

Point a Render Blueprint or Docker Web Service at the repository. [render.yaml](../render.yaml) configures:

- Docker runtime using `./Dockerfile`
- Health check at `/health`
- `LLM_DRIVER=mock` and `TTS_DRIVER=elevenlabs` by default (add `ELEVENLABS_API_KEY` — and optionally `LLM_DRIVER=openai` + `OPENAI_API_KEY` or `LLM_DRIVER=anthropic` + `ANTHROPIC_API_KEY` — as secret environment variables in the Render dashboard).

## Verify a change

The repo includes three fast, offline checks that cover different layers of the system. Run them after editing PHP logic, pipeline contracts or runtime wiring:

### 1. End-to-end offline pipeline check

```sh
php bin/console demo:verify
```

Runs `fixtures/coffee-grinder.json` with `LLM_DRIVER=mock` (via `bin/mock-llm-server` and TPF’s Tier-1 `llm.query`) and `TTS_DRIVER=wav` against the real `tpf dev` runtime and checks:

- All six PHP-executed stages (around Tier-1 `llm.query`) completed in order.
- Discount calculation (`SAVE 24%`) and beat timeline (`[3000, 11000, 15000]` ms).
- Slide PNG dimensions (`1080 × 1920`).
- MP4 streams and duration via `ffprobe` (`h264`, `1080 × 1920`, `aac`, ~15 s) when FFmpeg is installed, or complete storyboard artefacts when FFmpeg is absent.
- When native replay is enabled, exactly one replay JSON exists under `output/<jobId>/replay/` with all seven authored stage names, six transitions and `start`/`emit`/`success` events for each stage.

### 2. Narration trimming, script validation and fixture unit check

```sh
php tools/verify-narration.php
```

Exercises `NarrationAudio` silence trimming and WAV header framing, runs `IngestAndValidateProductStep`, `MockScriptAdapter` and `ValidateShortScriptStep` (including deterministic fallback when model output drifts) against a non-coffee GBP fixture, and verifies that `ScriptFormat::decode()` rejects incomplete narration lines.

### 3. Signed protocol, Tier-1 `llm.query` and secret-isolation check

```sh
python3 tools/verify-connectors.py
```

Starts `tpf dev` against a lightweight signed HTTP test double and a mock OpenAI `/v1/chat/completions` server and verifies:

- Every PHP request carries a valid HMAC signature (`X-TPF-Worker-Signature`) and connector auth challenge proof.
- Pure PHP stages (Stages 1 and 5) never receive a `secrets` payload or the LLM API key.
- Stage 4 (`Generate Short Script`) runs directly inside TPF via Tier-1 `llm.query`, sends `Authorization: Bearer <llm-api-key>`, excludes trusted `prepared` from the model-facing JSON Schema, projects only `product` into the user prompt, and overwrites any forged `prepared` field returned by the model.
- Tier-2 media Command stages receive a `dispatchIdentity.providerIdempotencyKey`.
- Re-submitting the same `executionKey` returns the original result without dispatching any stage (neither Tier-1 LLM nor PHP stages) a second time.

Optional environment variables for `verify-connectors.py`:

- `VERIFY_WITHOUT_PROVIDER_KEYS=1` — verifies execution with no `--connector-secret` flags.
- `VERIFY_REPLAY_OUTPUT=/path/to/replay.json` — copies the emitted native replay to a file when replay is enabled.

## Diagnosing a job from its artefacts

When a job misbehaves or produces a warning, follow the symptom to the right file:

```mermaid
flowchart TD
    Issue["Something looks wrong with a job"] --> Q1{"HTTP 422 invalid?"}
    Q1 -- "Yes" --> FixInput["Read error in response or output/{jobId}/telemetry.jsonl"]
    Q1 -- "No" --> Q2{"Fell back to mock script, silent audio or storyboard?"}
    Q2 -- "Yes" --> Warn["Check warning field, telemetry.jsonl and ffmpeg.log"]
    Q2 -- "No" --> Q3{"Stage timed out or failed with HTTP 502?"}
    Q3 -- "Yes" --> Replay["Inspect native replay JSON, engine.log and connector-host.log"]
```

### Where files live

- **Per-job media and telemetry** (`output/<jobId>/`):
  - `telemetry.jsonl`: one JSON line per PHP-executed stage with adapter used, duration, cache hit/miss and warnings.
  - `storyboard.json`, `captions.srt`, `render.sh`, `slide-1.png`–`slide-3.png`, `voiceover.wav`, `video.mp4`.
  - `ffmpeg.log` and `voiceover-ffmpeg.log`: created when FFmpeg runs for video composition or ElevenLabs clip decoding.
  - `result.json`: written by `bin/console demo:run` and `demo:verify`.
- **Runtime state, logs and native replays**:
  - In **CLI mode** (`demo:run` / `demo:verify`), runtime files live directly inside `output/<jobId>/`: `pipeline.yaml` (driver-resolved runtime copy), `replay/*.json` (when enabled), `dev-state/`, `engine.log`, `php-host.log`, `connector-host.log` and `mock-llm.log` (when `LLM_DRIVER=mock`).
  - In **web server mode** (`serve`), the shared runtime writes to `storage/runtime/<runtimeId>/`: `pipeline.yaml`, `replay/*.json`, `dev-state/`, `engine.log`, `php-host.log`, `connector-host.log`, `mock-llm.log` and `web.log`.

If a video fell back to `storyboard`, you can re-run `sh output/<jobId>/render.sh` on any machine with FFmpeg installed to inspect the exact FFmpeg command and error output directly.
