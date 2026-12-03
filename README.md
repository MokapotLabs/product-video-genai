# Product video generator (PHP edition)

Turn an affiliate product JSON object into a vertical 1080 × 1920 MP4 with captions, product artwork and optional narration. The three sample products and their photos, prices, ratings and affiliate links are fictional.

If you are coming from everyday PHP development and have never touched The Pipeline Framework (TPF) before, this demo is designed to feel immediately familiar. All the product rules, script validation, image work and FFmpeg assembly are plain PHP 8.3. A single native `tpf` binary runs the seven stages declared in [pipeline.yaml](pipeline.yaml), calls OpenAI, Ollama or Anthropic directly through TPF’s built-in `llm.query` connector (so you write zero PHP LLM HTTP client code), isolates provider credentials from your PHP processes, prevents duplicate job execution and records a complete timeline of every run — with no JVM, no message broker to maintain and no Kubernetes manifests to wrestle with.

```mermaid
flowchart LR
    A["Product JSON"] --> B["PHP browser UI or CLI"]
    B --> C["tpf dev runtime"]
    C --> D["Pure PHP rules (validation and script checks)"]
    C --> E["Built-in TPF llm.query (Ollama, OpenAI or Anthropic)"]
    C --> F["PHP media connectors (images, GD, voiceover, FFmpeg)"]
    C --> G["MP4 or storyboard bundle"]
    C --> H["Native replay JSON"]
```

## Quick start

You’ll need 64-bit PHP 8.3+ with cURL and GD/FreeType, FFmpeg with `libx264` and `drawtext`, and `ffprobe` to verify MP4 output. Install a `tpf` CLI that supports PHP generation and `tpf dev --replay-dir`. On macOS, use Homebrew or download a [native release archive](https://github.com/The-Pipeline-Framework/pipelineframework-cli/releases).

```sh
brew install The-Pipeline-Framework/tap/tpf
```

From the repository root:

```sh
bin/build
cp -n .env.example .env
php bin/console demo:verify
php bin/console serve
```

A quick tour of what just happened:

1. `bin/build` reads [pipeline.yaml](pipeline.yaml) and generates typed PHP 8.3 classes (`generated/types.php`), the loopback PHP host (`generated/host.php`) and TPF’s contract metadata under `generated/META-INF/pipeline/`.
2. `php bin/console demo:verify` runs the full seven-stage pipeline offline against `fixtures/coffee-grinder.json` using a deterministic loopback mock for `llm.query` and silent audio, so it needs no API keys. It verifies the slides, checks the rendered MP4 with `ffprobe` and confirms that TPF wrote a complete native replay when enabled.
3. `php bin/console serve` starts the web UI and API on [http://127.0.0.1:8080/](http://127.0.0.1:8080/).

In the browser, **Coffee grinder**, **Kiteboard** and **Padel racket** load sample product JSON into the editor. Click **Generate Video** to submit a job. To render a fixture from the terminal using your configured `.env` drivers, run:

```sh
php bin/console demo:run fixtures/kiteboard.json
```

PHP uses its bundled autoloader locally if you skip Composer. If FFmpeg is unavailable (or disabled with `FFMPEG_BIN=off`), the job still completes and produces a storyboard bundle containing slides, captions, audio and a runnable `render.sh` script.

## Why TPF is worth a look

Most multi-step PHP jobs start cleanly and gradually turn into fragile glue: retry loops inside controllers, API keys sitting in the same environment as parsing code, temp files left behind after a timeout, and a pile of cluster configuration just to run background workers reliably.

TPF separates the application work you care about from the plumbing around it:

- **Plain PHP where it counts**: your product rules, adapters and media code stay ordinary, readable PHP 8.3.
- **One blueprint, typed end to end**: [pipeline.yaml](pipeline.yaml) defines the stages, timeouts and typed payloads; `tpf generate` keeps PHP DTOs and runtime wiring in sync.
- **Built-in LLM connector, zero boilerplate**: TPF’s Tier-1 `llm.query` connector handles OpenAI, Ollama and Anthropic structured JSON calls in-process with schema enforcement — no curl wrappers or LLM SDKs in PHP.
- **Credentials stay away from business logic**: LLM API keys stay strictly inside the TPF engine (neither PHP process ever sees them), and ElevenLabs keys are scoped only to the media connector host.
- **Built-in visibility when something fails**: every execution writes a native replay JSON file recording every stage, transition and outcome, alongside per-stage PHP telemetry.
- **Simple to run and deploy**: run locally with one binary or ship a single zero-JVM Docker container on Render — no EKS cluster, Helm chart sprawl or bespoke queue orchestration required.

If you want the fuller story behind those ideas — including why keeping decisions separate from I/O pays off and how TPF avoids Kubernetes operational overhead — start with [Why TPF works well for PHP teams](docs/why-tpf-for-php.md).

## Owner’s handbook

| Page | Use it to |
| --- | --- |
| [Why TPF works well for PHP teams](docs/why-tpf-for-php.md) | See how the architecture compares to familiar PHP workers, why separating rules from I/O helps and how it avoids EKS complexity. |
| [Architecture](docs/architecture.md) | Follow a job end to end, understand the six stages and find where to make changes in PHP. |
| [Product API](docs/product-api.md) | Submit a product over HTTP, check field limits and consume the resulting MP4 or storyboard files. |
| [Operating the demo](docs/operations.md) | Configure LLM/TTS drivers, deploy with Docker or Render, verify changes and diagnose failed jobs. |
