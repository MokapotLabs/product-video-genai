# Architecture

[Back to the README](../README.md)

This page walks through how a single product video job travels through the system, how work is divided between pure PHP functions, TPF’s built-in Tier-1 `llm.query` connector and Tier-2 PHP media connectors, and where to go when you want to change something. If you want the broader rationale behind these choices first, see [Why TPF works well for PHP teams](why-tpf-for-php.md).

The walkthrough uses the PHP edition and links to its files. The Node and Python editions run the same shared [pipeline.yaml](../pipeline.yaml) with the same processes, stages and boundaries; [Three editions, one pipeline](editions.md) lists the matching file in each language.

## Follow one job

When a request arrives from the browser UI, the HTTP API or the CLI, the PHP entry point assigns a fresh 32-character hex job ID. [Generation.php](../php/src/Support/Generation.php) then submits a typed `VideoRequest` to the local TPF runtime at `POST /runs`, using tenant `default` and the job ID as its `executionKey`.

From there, TPF orchestrates all seven stages in the order declared in [pipeline.yaml](../pipeline.yaml), passing each stage’s typed output as the next stage’s input. Stage 4 (`Generate Short Script`) runs directly inside TPF’s built-in Tier-1 `llm.query` connector against Ollama, OpenAI, Anthropic or the local offline mock, while pure PHP rules and local media stages execute on their dedicated loopback hosts.

```mermaid
sequenceDiagram
    participant App as PHP entry point
    participant TPF as tpf dev runtime
    participant Fn as PHP function host
    participant Conn as PHP media connector host
    participant LLM as Ollama / OpenAI / Anthropic
    App->>TPF: POST /runs (VideoRequest + job ID)
    TPF->>Fn: Stage 1: validate and normalise product
    Fn-->>TPF: ProductDetails
    TPF->>Conn: Stages 2 and 3: fetch images and prepare artwork
    Conn-->>TPF: PreparedProduct
    TPF->>LLM: Stage 4 (Tier-1 llm.query): generate structured 3-beat script
    LLM-->>TPF: Script beats (TPF merges trusted prepared fields)
    TPF->>Fn: Stage 5: validate spoken word limits and punctuation
    Fn-->>TPF: ScriptedProduct
    TPF->>Conn: Stages 6 and 7: synthesise voiceover and compose MP4
    Conn-->>TPF: VideoResult
    TPF-->>App: VideoResult and executionId
```

## Processes and credential boundaries

[Runtime.php](../php/src/Support/Runtime.php) manages the local processes on loopback ports (`127.0.0.1`):

1. **PHP function host** (`php bin/function-host`): runs pure PHP domain stages (`IngestAndValidateProductStep` and `ValidateShortScriptStep`). It receives only its loopback port and the per-runtime HMAC signing secret.
2. **PHP media connector host** (`php bin/function-host connector`): runs Tier-2 stages that fetch allowlisted images, render GD slides, call ElevenLabs or invoke FFmpeg. It receives media/TTS environment variables and only the scoped `elevenlabs-api-key` from TPF — never any LLM API key.
3. **`tpf dev` runtime**: validates the generated contract, executes Tier-1 `llm.query` in-process using the host-only `llm-api-key` (which never leaves TPF), persists crash-safe state under `dev-state/`, writes native replays under `replay/` when enabled, signs every outbound PHP call with the shared secret and exposes `/health` and `/runs`.

```mermaid
flowchart LR
    Entry["PHP CLI or web server (public/index.php)"] -->|HTTP /runs| TPF["tpf dev runtime — state, replay and Tier-1 llm.query"]
    TPF -->|HTTPS + host-only llm-api-key| LLM["Ollama, OpenAI, Anthropic or mock LLM"]
    TPF -->|Signed HTTP, no API keys| Fn["PHP function host (product and script rules)"]
    TPF -->|Signed HTTP + elevenlabs-api-key| Conn["PHP media connector host (images, GD, TTS, FFmpeg)"]
    Env[".env provider keys"] -.->|--connector-secret| TPF
```

In CLI mode (`demo:run` and `demo:verify`), [bin/console](../php/bin/console) starts a fresh runtime inside the job’s output directory and shuts it down cleanly when the job finishes. In web mode (`serve`), it starts one shared runtime under `storage/runtime/<id>/` and reuses it across HTTP requests.

## Separating product rules from external I/O

Stages 1 and 5 only make decisions on plain data. Given the same input, [IngestAndValidateProductStep.php](../php/src/Pipeline/IngestAndValidateProductStep.php) always returns the same normalised `ProductDetails`, and [ValidateShortScriptStep.php](../php/src/Pipeline/ValidateShortScriptStep.php) always enforces the exact same word budgets, caption lengths and punctuation rules (falling back deterministically to [MockScriptAdapter.php](../php/src/Adapter/MockScriptAdapter.php) if a model drifts) — without contacting any service or writing any file. Their wrappers in [VideoHandlers.php](../php/src/Pipeline/VideoHandlers.php) record telemetry outside those decisions.

Keeping decisions in code that takes values and returns values, while placing transport, storage and provider calls in the outer layer, is known as **Functional Core, Imperative Shell (FCIS)**. TPF keeps product rules, script formatting rules and local media handling in PHP, while taking over stage ordering, structured LLM calls, timeouts, signing and execution tracking. See [TPF’s FCIS documentation](https://pipelineframework.org/architecture/fcis) for the full background.

### Tier-1 built-in vs Tier-2 custom connectors

TPF separates external boundaries into two practical categories here:

- **Tier-1 built-in protocol connectors** (like `llm.query`) run directly inside the native `tpf` binary using standard JSON-over-HTTP protocols. For `Generate Short Script`, `pipeline.yaml` declares `promptPath: product` and `carryFields: { prepared: "." }`, so TPF projects only `{"beats": [...]}` to the model’s JSON Schema, keeps trusted fields (`jobId`, `affiliateUrl`, `slides`) out of the model’s hands, and merges `prepared` back in before canonical validation.
- **Tier-2 custom PHP connectors** (`polyglot.connector`) handle local libraries and app-specific media workflows that belong in PHP: SSRF-checked image staging (**Query**), GD artwork (**Command**), ElevenLabs + FFmpeg narration editing (**Command**) and FFmpeg video composition (**Command**). TPF attaches a `dispatchIdentity` (including an idempotency key) to every Command dispatch.

### The seven stages in order

| # | Stage in `pipeline.yaml` | Boundary | Timeout | What it produces |
| --- | --- | --- | --- | --- |
| 1 | Ingest And Validate Product | Pure PHP [Function](../php/src/Pipeline/IngestAndValidateProductStep.php) | — | `ProductDetails` with normalised price, `SAVE N%` badge, specs and frames. |
| 2 | Fetch Product Images | Tier-2 PHP [Query](../php/src/Connector/ProductImageQuery.php) (`image-io`) | 18 s | `FetchedProduct` with staged image filenames, or empty entries when fallback artwork will be generated locally. |
| 3 | Prepare Product Artwork | Tier-2 PHP [Command](../php/src/Connector/PrepareArtworkCommand.php) (`video-io`) | 110 s | `PreparedProduct` with rendered 1080 × 1920 slides (`slide-1.png` to `slide-3.png`) and composite layers. |
| 4 | Generate Short Script | **Tier-1 TPF `llm.query`** (`script-llm`, `decide`) | 45 s | `ScriptedProduct` with model-authored `beats` and trusted `prepared` carried through by TPF. |
| 5 | Validate Short Script | Pure PHP [Function](../php/src/Pipeline/ValidateShortScriptStep.php) | — | `ScriptedProduct` verified against spoken word budgets and punctuation (with deterministic fallback if needed). |
| 6 | Synthesize Voiceover | Tier-2 PHP [Command](../php/src/Connector/SynthesizeVoiceoverCommand.php) (`speech-io`) | 75 s | `VoicedProduct` with `voiceover.wav` and measured (or fallback) beat timestamps. |
| 7 | Compose Vertical Video | Tier-2 PHP [Command](../php/src/Connector/ComposeVideoCommand.php) (`video-io`) | 110 s | `VideoResult` identifying either the rendered `video.mp4` or a `storyboard` bundle. |

All seven stages are `ONE_TO_ONE`: each takes one typed payload and returns one typed payload on success.

You will see two related views when inspecting a run:

- The **native replay** (`replay/*.json`, when enabled on `tpf dev`) uses all seven authored names from [pipeline.yaml](../pipeline.yaml) (including Tier-1 `Generate Short Script`).
- The **PHP stage telemetry** (`telemetry.jsonl`) records the six PHP-executed stages (`IngestAndValidateProductStep`, `FetchProductImagesQuery`, `PrepareProductArtworkCommand`, `ValidateShortScriptStep`, `SynthesizeVoiceoverCommand`, `ComposeVerticalVideoCommand`).

## Where to make a change

Treat each edition's `generated/` folder as build output rather than source code. Whenever you change a stage, connector operation or typed payload in the shared [pipeline.yaml](../pipeline.yaml), run `bin/build` in **every** edition you keep, then run `python3 tools/check-shared-contract.py` from the repository root to confirm that none is stale:

```sh
(cd php && bin/build) && (cd node && bin/build) && (cd python && bin/build)
python3 tools/check-shared-contract.py
```

Then update the handwritten bindings in [VideoHandlers.php](../php/src/Pipeline/VideoHandlers.php) or [VideoConnectors.php](../php/src/Connector/VideoConnectors.php) to match the regenerated interfaces. Note that Tier-1 connectors like `script-llm` (`provider: llm.query`) do not generate PHP connector methods — they are executed directly by TPF. If you add, remove or reorder stages, also update the expected stage list used by `demo:verify` in each edition ([php/bin/console](../php/bin/console), [node/src/console.ts](../node/src/console.ts) and [python/product_video/console.py](../python/product_video/console.py)).

| What you want to change | Where to start |
| --- | --- |
| Accept a new product field or adjust savings calculation | [IngestAndValidateProductStep.php](../php/src/Pipeline/IngestAndValidateProductStep.php). Update `pipeline.yaml` and run `bin/build` if later stages need the new field. |
| Adjust the LLM system prompt, temperature or token budget | The `script-llm` binding in [pipeline.yaml](../pipeline.yaml) (executed directly by TPF’s Tier-1 `llm.query` connector). |
| Adjust spoken beat rules or offline fallback script | [ValidateShortScriptStep.php](../php/src/Pipeline/ValidateShortScriptStep.php), [ScriptFormat.php](../php/src/Adapter/ScriptFormat.php) and [MockScriptAdapter.php](../php/src/Adapter/MockScriptAdapter.php). |
| Change narration trimming, pacing or TTS provider | [SynthesizeVoiceoverCommand.php](../php/src/Connector/SynthesizeVoiceoverCommand.php), [VoiceoverAdapter.php](../php/src/Adapter/VoiceoverAdapter.php) and [NarrationAudio.php](../php/src/Video/NarrationAudio.php). Captions and shot durations follow the beat timings produced here. |
| Change slide typography, layout or Ken Burns motion | [SlideArtwork.php](../php/src/Video/SlideArtwork.php) and [ComposeVideoCommand.php](../php/src/Connector/ComposeVideoCommand.php). |
| Change image allowlist or download limits | [ProductImageQuery.php](../php/src/Connector/ProductImageQuery.php). |
| Change HTTP routes, response shape or the demo page | [php/public/index.php](../php/public/index.php), [Generation.php](../php/src/Support/Generation.php) and [web/demo.html](../web/demo.html). |

After changing domain or media behaviour, run `demo:verify` for the edition you changed and test a fixture affected by your change. If the change is meant to apply everywhere, mirror it in the other editions using the file map in [Three editions, one pipeline](editions.md). After changing a generated contract or runtime binding, also run the [signed protocol check](operations.md#verify-a-change). Remember that a **native replay** is TPF’s execution record of what happened; it does not embed media bytes or guarantee that a paid external call can be re-executed free of charge.
