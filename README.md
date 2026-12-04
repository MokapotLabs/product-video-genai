# Product video generator: PHP, Node, Python and Spring Boot editions

Turn an affiliate product JSON object into a vertical 1080 × 1920 MP4 with captions, product artwork and optional narration. The three sample products and their photos, prices, ratings and affiliate links are fictional.

The PHP, Node (TypeScript), Python and Spring Boot editions all run **one shared [pipeline.tpl](pipeline.tpl)**. It declares the seven stages, their typed payloads, timeouts and the LLM settings. The PHP, Node and Python editions use generated hosts. Spring Boot binds ordinary Java services through TPF’s Spring host starter. All four use the same TPF execution engine.

TPF calls OpenAI, Ollama or Anthropic directly through its built-in `llm.query` connector (so none of the editions contains LLM HTTP client code), keeps provider credentials away from your code, prevents duplicate job execution and records a complete timeline of every run — with no JVM, no message broker to maintain and no Kubernetes manifests to wrestle with.

```mermaid
flowchart LR
    Y["pipeline.tpl (shared)"] --> G["tpf generate"]
    G --> P["php/generated (PHP types and host)"]
    G --> N["node/generated (TypeScript types and host)"]
    G --> PY["python/generated (Python types and host)"]
    G --> J["Spring Boot contract check (Java records)"]
    Y --> D["tpf dev runtime"]
    D --> E["Built-in TPF llm.query"]
    D --> H["Your edition's function and media hosts"]
    H --> V["MP4 or storyboard bundle"]
```

## What is shared and what is not

| Shared at the repository root | Owned by each edition (`php/`, `node/`, `python/`, `spring/`) |
| --- | --- |
| [pipeline.tpl](pipeline.tpl): stages, types, timeouts and LLM prompt | Product validation and script checks (the two pure stages) |
| [fixtures/](fixtures): sample products and studio photos | Media connectors: image fetching, slide artwork, voiceover and FFmpeg |
| [web/demo.html](web/demo.html): the browser UI | The small web server, CLI and runtime launcher |
| `.env`: driver settings and API keys | `bin/build`, which runs `tpf generate` for that language |
| [tools/](tools): language-neutral contract and boundary checks | A Dockerfile, built from the repository root |

Because every edition compiles the same file, they share one contract fingerprint. [tools/check-shared-contract.py](tools/check-shared-contract.py) proves it, and fails if someone adds a second pipeline file. The editions are interchangeable: they serve the same HTTP API, produce the same `render.sh`, captions and storyboard for the same input, and write the same telemetry stage names.

## Quick start

Every edition needs a `tpf` build that accepts `.tpl` in both `tpf generate` and `tpf dev` and supports `tpf dev --replay-dir`. The Homebrew `26.12.2` release does not read TPL. While TPL support is in development, put a compatible CLI build on `PATH` before running the commands below.

FFmpeg (with `libx264` and `drawtext`) and `ffprobe` are needed to render and verify MP4s. Without FFmpeg, jobs produce a storyboard bundle.

```sh
cp -n .env.example .env
```

Then pick an edition. Each one has the same three commands: `demo:verify` (offline end-to-end check, no API keys), `demo:run` (one product with your `.env` drivers) and `serve` (browser UI and API on [http://127.0.0.1:8080/](http://127.0.0.1:8080/)).

### PHP 8.3 (`php/`)

Needs 64-bit PHP 8.3+ with cURL and GD/FreeType.

```sh
cd php
bin/build
php bin/console demo:verify
php bin/console serve
```

### Node 22.18+ (`node/`)

Runs TypeScript directly with Node’s built-in type stripping, so there is no compile step. Slides are drawn with [@napi-rs/canvas](https://github.com/Brooooooklyn/canvas) (Skia), which ships prebuilt binaries.

```sh
cd node
npm install
bin/build
node bin/console.ts demo:verify
node bin/console.ts serve
```

### Python 3.12+ (`python/`)

Uses the standard library for HTTP and processes, and [Pillow](https://python-pillow.github.io/) for slides.

```sh
cd python
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
bin/build
.venv/bin/python bin/console demo:verify
.venv/bin/python bin/console serve
```

### Spring Boot (JDK 25)

Needs JDK 25, Maven and TrueType fonts. Install cURL if you want to fetch optional remote product images. The build checks the Java records against the shared contract. The launcher starts separate Spring Boot processes for the signed function and connector hosts.

```sh
cd spring
bin/build
bin/console demo:verify
bin/console serve
```

A quick tour of what just happened:

1. `bin/build` reads the shared [pipeline.tpl](pipeline.tpl) and produces TPF’s contract metadata. PHP, Node and Python also generate their typed payloads and loopback hosts under `generated/`. Spring Boot checks its Java records against the contract under `target/contract/`.
2. `demo:verify` runs all seven stages offline against `fixtures/coffee-grinder.json`, using a deterministic loopback mock for `llm.query` and silent audio. It checks the slides, checks the MP4 with `ffprobe` when FFmpeg is present and confirms that TPF wrote a complete native replay.
3. `serve` starts the web UI and API. **Coffee grinder**, **Kiteboard** and **Padel racket** load sample product JSON; **Generate Video** submits a job.

To render another fixture with your configured drivers, pass it to `demo:run`, for example `php bin/console demo:run ../fixtures/kiteboard.json`.

### Local narration with Ollama

Run `ollama pull phonon`, then set `LLM_DRIVER=ollama` and `TTS_DRIVER=ollama` in the repository’s `.env`. Start your preferred edition with FFmpeg available. Ollama writes the script with the configured chat model and the voiceover connector requests Freya from Phonon. No ElevenLabs key is needed. See [driver settings](docs/operations.md#configuring-drivers) for model, voice and endpoint overrides.

## Why TPF is worth a look

Most multi-step jobs start cleanly and gradually turn into fragile glue: retry loops inside controllers, API keys sitting in the same environment as parsing code, temp files left behind after a timeout, and a pile of cluster configuration just to run background workers reliably.

TPF separates the application work you care about from the plumbing around it:

- **Plain code where it counts**: product rules, adapters and media code stay ordinary PHP, TypeScript or Python.
- **One blueprint, typed end to end, in any language**: [pipeline.tpl](pipeline.tpl) defines the stages and payloads once; `tpf generate` keeps each language’s types and runtime wiring in sync with it. Swapping an edition does not change the contract.
- **Built-in LLM connector, zero boilerplate**: TPF’s Tier-1 `llm.query` connector handles OpenAI, Ollama and Anthropic structured JSON calls with schema enforcement — no LLM SDKs in any edition.
- **Credentials stay away from business logic**: LLM API keys stay inside the TPF engine, and ElevenLabs keys reach only the media connector host.
- **Built-in visibility when something fails**: every execution writes a native replay JSON file recording every stage, transition and outcome, alongside per-stage telemetry.
- **Simple to run and deploy**: each edition can run in a single container on Render. The Spring Boot container includes a JRE for its hosts.

If you want the fuller story behind those ideas — including why keeping decisions separate from I/O pays off — start with [Why TPF works well for PHP teams](docs/why-tpf-for-php.md).

## Owner’s handbook

| Page | Use it to |
| --- | --- |
| [Four editions, one pipeline](docs/editions.md) | Find the matching file in each language, see what the shared contract guarantees and add another edition. |
| [Why TPF works well for PHP teams](docs/why-tpf-for-php.md) | See how the architecture compares to familiar PHP workers, why separating rules from I/O helps and how it avoids EKS complexity. |
| [Architecture](docs/architecture.md) | Follow a job end to end, understand the seven stages and find where to make changes. |
| [Product API](docs/product-api.md) | Submit a product over HTTP, check field limits and consume the resulting MP4 or storyboard files. |
| [Operating the demo](docs/operations.md) | Configure LLM/TTS drivers, deploy with Docker or Render, verify changes and diagnose failed jobs. |
