# Operating the demo

[Back to the README](../README.md)

This page covers local prerequisites, driver configuration, single-container deployment (Docker and Render), verifying changes and diagnosing a job from its output artefacts.

## Local prerequisites

You need the shared tools once, plus the runtime for whichever edition you use.

| Requirement | Why it is needed |
| --- | --- |
| TPL-capable `tpf` CLI | Compiles [pipeline.tpl](../pipeline.tpl) into each language’s types and host (`tpf generate`) and runs the local pipeline runtime with built-in Tier-1 `llm.query` (`tpf dev`). Node and Python also accept a `TPF_BIN` command, for example a locally built CLI. |
| FFmpeg (`libx264`, `drawtext`) and `ffprobe` | Encodes 1080 × 1920 MP4 videos and decodes ElevenLabs narration clips. Optional if you only want storyboard bundles, though `ffprobe` is used by `demo:verify` when FFmpeg is present. |
| PHP edition: PHP 8.3+ (64-bit) with `curl` and `gd` (FreeType, JPEG, PNG, WebP) | Runs the web server, CLI, generated hosts and GD slide artwork. `pcntl` is optional locally and enables clean `SIGINT`/`SIGTERM` shutdown. |
| Node edition: Node 22.18+ and npm | Runs the TypeScript sources directly (built-in type stripping) and installs `@napi-rs/canvas` for slide artwork. |
| Python edition: Python 3.12+ | Runs the sources with the standard library; `pip install -r requirements.txt` adds Pillow for slide artwork. |
| Spring Boot edition: JDK 25, Maven and TrueType fonts | Builds and runs the Spring Boot application and its two signed host processes. Java2D draws the artwork. Install cURL for allow-listed image downloads. |
| Python 3 (any edition) | Runs the language-neutral checks in [tools/](../tools). |

The Spring Boot edition requires a JDK and Maven for its application build. The native TPF runtime is shared across editions.

## Configuring drivers

Copy `.env.example` to `.env` at the repository root for local runs; every edition reads the same file. In Docker or Render, supply the same keys as container environment variables.

| Variable | Default | Options and behaviour |
| --- | --- | --- |
| `LLM_DRIVER` | `ollama` | `ollama`, `openai`, `anthropic` or `mock`. Executed directly by TPF’s built-in Tier-1 `llm.query` connector (`script-llm` in `pipeline.tpl`). In `mock` mode, each runtime launcher starts a loopback OpenAI-compatible mock server so offline runs still exercise the real Tier-1 wire path. |
| `OLLAMA_BASE_URL` | `http://127.0.0.1:11434` | Local Ollama endpoint when `LLM_DRIVER=ollama`. |
| `OLLAMA_MODEL` | `gemma4:12b-it-qat` | Ollama model name. |
| `OPENAI_BASE_URL` | `https://api.openai.com/v1` | OpenAI-compatible chat completions base URL when `LLM_DRIVER=openai`. |
| `OPENAI_API_KEY` | *(empty)* | Passed to `tpf dev` as host-only `--connector-secret llm-api-key=...` when `LLM_DRIVER=openai`. Never leaves TPF and never enters any edition's processes. |
| `OPENAI_MODEL` | `gpt-4.1-mini` | Model name sent to `OPENAI_BASE_URL`. |
| `ANTHROPIC_BASE_URL` | `https://api.anthropic.com/v1` | Anthropic Messages API base URL when `LLM_DRIVER=anthropic`. |
| `ANTHROPIC_API_KEY` | *(empty)* | Passed to `tpf dev` as host-only `--connector-secret llm-api-key=...` when `LLM_DRIVER=anthropic`. Never leaves TPF and never enters any edition's processes. |
| `ANTHROPIC_MODEL` | `claude-sonnet-4-5` | Claude model name sent to `ANTHROPIC_BASE_URL`. |
| `TTS_DRIVER` | `elevenlabs` | `elevenlabs` for hosted speech, `ollama` for local Phonon speech, or `wav` for silent audio. A missing key for ElevenLabs, a speech request failure or missing FFmpeg falls back to silent WAV with a warning and default beat timings. |
| `ELEVENLABS_API_KEY` | *(empty)* | Passed to `tpf dev` as a scoped `--connector-secret` (`elevenlabs-api-key`) only when `TTS_DRIVER=elevenlabs`. Never exposed to the pure function host. |
| `ELEVENLABS_VOICE_ID` | `21m00Tcm4TlvDq8ikWAM` | ElevenLabs voice ID. |
| `ELEVENLABS_MODEL` | `eleven_v4` | ElevenLabs synthesis model. Generated clips are cached locally under `<edition>/storage/cache/tts/` to avoid paying twice for identical narration lines. |
| `OLLAMA_TTS_BASE_URL` | `OLLAMA_BASE_URL` | Ollama server for speech. The voiceover connector posts to `/v1/audio/speech`. Use a host-reachable URL when the edition runs in a container. |
| `OLLAMA_TTS_MODEL` | `phonon` | Pull the model on the Ollama host before running. |
| `OLLAMA_TTS_VOICE` | `Freya` | Voice requested from the selected model. Use `default` if your model tag only ships one voice. |
| `IMAGE_HOST_ALLOWLIST` | *(empty)* | Comma-separated HTTPS hostnames allowed for remote `frames[].imageUrl` downloads. When empty, the demo uses bundled/generated slides. Allowed hosts are still restricted to port 443, public global IP addresses, 5 MB max size, 12 megapixels max and JPEG/PNG/WebP formats (see the image query connector in each edition). |
| `FFMPEG_BIN` | `ffmpeg` | Path to FFmpeg, or set `FFMPEG_BIN=off` to exercise the storyboard fallback path on purpose. |
| `FFPROBE_BIN` | `ffprobe` | Path to `ffprobe` used by `demo:verify`. |
| `FONT_PATH` / `DISPLAY_FONT_PATH` | System DejaVu fonts | Optional overrides for caption and headline TrueType fonts. |
| `PORT` | `8080` | Port used by `serve` when no `host:port` argument is given. |
| `PHP_CLI_SERVER_WORKERS` | `2` (in Docker) | PHP edition only: number of PHP built-in server workers handling HTTP requests. |

To run both models locally, use a speech-capable [Ollama installation on Apple Silicon](https://ollama.com/library/phonon), pull `phonon`, and set `LLM_DRIVER=ollama` and `TTS_DRIVER=ollama`. FFmpeg resamples each WAV before the shared speech trimming and beat alignment. Ollama mode needs no API key. ElevenLabs retains its own disk cache.

## Deploying with Docker or Render

Each edition has a Dockerfile for [PHP](../php/Dockerfile), [Node](../node/Dockerfile), [Python](../python/Dockerfile) or [Spring Boot](../spring/Dockerfile). [render.yaml](../render.yaml) defines the four services. Spring Boot builds with Maven and runs with a JRE in its final image. All editions run the native TPF binary.

The images are built from the **repository root**, not from the edition folder, because each one needs the shared `pipeline.tpl`, `fixtures/` and `web/`. At build time, every Dockerfile:

1. Downloads the checksum-verified native `tpf` binary for `linux-x86_64` or `linux-aarch_64`.
2. Installs its language runtime (PHP 8.3 with `gd`, Node 24, Python 3.13 or Java 25), FFmpeg, DejaVu fonts and `tini`.
3. Copies the shared files, runs `tpf generate` for its language against `../pipeline.tpl` and runs its fast unit check.
4. Drops root privileges and starts `serve 0.0.0.0:${PORT}` under `tini`.

```mermaid
flowchart LR
    Client["Browser or API caller"] -->|"HTTPS on PORT 8080"| Web["Edition web server (/health and /api/v1/videos/generate)"]
    subgraph Container["Inside one container (Render or Docker)"]
        Web --> TPF["tpf dev runtime + Tier-1 llm.query (loopback)"]
        TPF --> Fn["Function host (loopback)"]
        TPF --> Conn["Media connector host and FFmpeg (loopback)"]
    end
```

### Build and run locally with Docker

From the repository root, choose `php`, `node`, `python` or `spring`:

```sh
docker build -f php/Dockerfile -t product-video-genai-php .
docker run --rm -p 8080:8080 \
  -e LLM_DRIVER=mock \
  -e TTS_DRIVER=wav \
  product-video-genai-php
```

The selected [native CLI archive](https://github.com/The-Pipeline-Framework/pipelineframework-cli/releases) needs TPL support. Docker uses the `latest` prerelease by default. To select a compatible version explicitly, pass `--build-arg TPF_CLI_VERSION=v<version>`. The `v26.12.2` archive cannot build this checkout.

### Deploy on Render

Point a Render Blueprint at the repository. [render.yaml](../render.yaml) defines one web service per edition, each with:

- Docker runtime using `./<edition>/Dockerfile` and the repository root as the build context
- Health check at `/health`
- `LLM_DRIVER=mock` and `TTS_DRIVER=elevenlabs` by default (add `ELEVENLABS_API_KEY` — and optionally `LLM_DRIVER=openai` + `OPENAI_API_KEY` or `LLM_DRIVER=anthropic` + `ANTHROPIC_API_KEY` — as secret environment variables in the Render dashboard)

Delete the services you do not need before applying the Blueprint; the editions are interchangeable, so most teams run one.

## Verify a change

The checks below are fast and offline. The first two run inside an edition folder; the last two are language-neutral and run from the repository root.

```mermaid
flowchart LR
    U["Unit check (per edition)"] --> E["demo:verify (per edition)"]
    E --> C["check-shared-contract.py (root)"]
    C --> B["verify-connectors.py (root)"]
```

### 1. End-to-end offline pipeline check

| Edition | Command (inside the edition folder) |
| --- | --- |
| PHP | `php bin/console demo:verify` |
| Node | `node bin/console.ts demo:verify` |
| Python | `.venv/bin/python bin/console demo:verify` |

Runs `fixtures/coffee-grinder.json` with `LLM_DRIVER=mock` (via the edition's `bin/mock-llm-server` and TPF’s Tier-1 `llm.query`) and `TTS_DRIVER=wav` against the real `tpf dev` runtime and checks:

- All six edition-executed stages (around Tier-1 `llm.query`) completed in order.
- Discount calculation (`SAVE 24%`) and beat timeline (`[3000, 11000, 15000]` ms).
- Slide PNG dimensions (`1080 × 1920`).
- MP4 streams and duration via `ffprobe` (`h264`, `1080 × 1920`, `aac`, ~15 s) when FFmpeg is installed, or complete storyboard artefacts when FFmpeg is absent.
- When native replay is enabled, exactly one replay JSON exists under `output/<jobId>/replay/` with all seven authored stage names, six transitions and `start`/`emit`/`success` events for each stage.

### 2. Narration trimming, script validation and fixture unit check

| Edition | Command (inside the edition folder) |
| --- | --- |
| PHP | `php tools/verify-narration.php` |
| Node | `node tools/verify-narration.ts` (and `npm run typecheck`) |
| Python | `.venv/bin/python tools/verify_narration.py` |

Exercises silence trimming and WAV header framing, runs product validation, the mock script and script validation (including the deterministic fallback when model output drifts) against a non-coffee GBP fixture, and verifies that incomplete narration lines are rejected.

### 3. One pipeline, one contract

```sh
python3 tools/check-shared-contract.py
```

Confirms that the checkout contains only the root `pipeline.tpl` as its pipeline source, that it compiles to an identical contract for PHP, TypeScript and Python, and that any existing `generated/` output and the Spring Boot contract under `target/contract/` match. See [Four editions, one pipeline](editions.md).

### 4. Signed protocol, Tier-1 `llm.query` and secret-isolation check

```sh
python3 tools/verify-connectors.py
```

Starts `tpf dev` against a lightweight signed HTTP test double (standing in for any edition's hosts) and a mock OpenAI `/v1/chat/completions` server, and verifies:

- Every host request carries a valid HMAC signature (`X-TPF-Worker-Signature`) and connector auth challenge proof.
- Pure function stages (Stages 1 and 5) never receive a `secrets` payload or the LLM API key.
- Stage 4 (`Generate Short Script`) runs directly inside TPF via Tier-1 `llm.query`, sends `Authorization: Bearer <llm-api-key>`, excludes trusted `prepared` from the model-facing JSON Schema, projects only `product` into the user prompt, and overwrites any forged `prepared` field returned by the model.
- Tier-2 media Command stages receive a `dispatchIdentity.providerIdempotencyKey`.
- Re-submitting the same `executionKey` returns the original result without dispatching any stage a second time.

Optional environment variables for `verify-connectors.py`:

- `VERIFY_WITHOUT_PROVIDER_KEYS=1` — verifies execution with no `--connector-secret` flags.
- `VERIFY_REPLAY_OUTPUT=/path/to/replay.json` — copies the emitted native replay to a file when replay is enabled.

Both root checks, and the Node and Python launchers, accept `TPF_BIN` to run a specific CLI build, for example `TPF_BIN="java -jar /path/to/tpf-cli-all.jar"`.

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

- **Per-job media and telemetry** (`<edition>/output/<jobId>/`):
  - `telemetry.jsonl`: one JSON line per edition-executed stage with adapter used, duration, cache hit/miss and warnings.
  - `storyboard.json`, `captions.srt`, `render.sh`, `slide-1.png`–`slide-3.png`, `voiceover.wav`, `video.mp4`.
  - `ffmpeg.log` and `voiceover-ffmpeg.log`: created when FFmpeg runs for video composition or ElevenLabs clip decoding.
  - `result.json`: written by `bin/console demo:run` and `demo:verify`.
- **Runtime state, logs and native replays**:
  - In **CLI mode** (`demo:run` / `demo:verify`), runtime files live directly inside `<edition>/output/<jobId>/`: `pipeline.tpl` (driver-resolved runtime copy), `replay/*.json` (when enabled), `dev-state/`, `engine.log`, the function and connector host logs, and `mock-llm.log` for editions that launch a mock as a separate process. Spring Boot names its host logs `spring-function-host.log` and `spring-connector-host.log`.
  - In **web server mode** (`serve`), the shared runtime writes to `<edition>/storage/runtime/<runtimeId>/`: `pipeline.tpl`, `replay/*.json`, `dev-state/`, `engine.log`, the host logs. Spring Boot writes its web log to standard output and starts the mock LLM in the web process.

If a video fell back to `storyboard`, you can re-run `sh <edition>/output/<jobId>/render.sh` on any machine with FFmpeg installed to inspect the exact FFmpeg command and error output directly.
