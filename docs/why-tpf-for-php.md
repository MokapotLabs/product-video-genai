# Why TPF works well for PHP teams

[Back to the README](../README.md)

If you have built real PHP systems for years, you have almost certainly written a workflow like this before: validate an incoming payload, fetch a few images, call an external API, render an asset and hand back a URL. The first version fits neatly in a controller or a queued job. Six months later, that same feature is carrying retry logic, provider timeouts, credential handling, half-written files, defensive logging and a deployment setup that takes more effort to maintain than the PHP code itself.

This page explains the practical ideas behind this demo before introducing any formal names for them, and shows where The Pipeline Framework (TPF) takes real operational weight off your shoulders.

## Start with the problem every PHP workflow hits

When validation, HTTP calls, paid third-party APIs and file writes all live inside one PHP service class or background worker, four small annoyances compound quickly:

1. **Testing slows down**: checking a simple discount calculation ends up needing mocks, temp folders or live credentials because everything is wired together.
2. **Every line of code can see every secret**: a validation helper or template formatter runs in the same process and environment as `OPENAI_API_KEY` and `ELEVENLABS_API_KEY`.
3. **Failures are expensive and murky**: if FFmpeg times out at stage 6, or a webhook fires twice, it is hard to tell exactly which stages finished and easy to pay for another voiceover call by accident.
4. **Infrastructure swallows the feature**: keeping workers healthy often pulls teams into queues, dead-letter plumbing, sidecars and Kubernetes configuration that have nothing to do with the product.

## Separate decisions from external work

This demo splits the work along a simple line.

Code that **decides what a product means** — checking currencies, computing the `SAVE 24%` badge, trimming labels, rejecting malformed URLs, and verifying that an AI-generated script obeys spoken word limits and punctuation — takes plain values in and returns plain values out. It does not make HTTP requests, touch disk or read provider secrets. Look at [IngestAndValidateProductStep.php](../php/src/Pipeline/IngestAndValidateProductStep.php) and [ValidateShortScriptStep.php](../php/src/Pipeline/ValidateShortScriptStep.php): both are short, pure PHP 8.3 classes. You can instantiate them in a tiny script like [tools/verify-narration.php](../tools/verify-narration.php) and test them in milliseconds with zero setup.

Code that **talks to the outside world** sits cleanly at the edges in two flavours:

- **Standard protocols built into TPF (Tier 1)**: calling Ollama, OpenAI or Anthropic for structured JSON scripts is handled directly by TPF’s built-in `llm.query` connector declared in [pipeline.tpl](../pipeline.tpl) — zero PHP HTTP client code and zero LLM API keys in any PHP process.
- **App-specific local media work (Tier 2)**: downloading allowlisted photos, drawing GD slides, editing ElevenLabs clips and running FFmpeg live in focused PHP connector classes.

```mermaid
flowchart TB
    subgraph Before["Typical all-in-one PHP worker"]
        direction LR
        B1["Controller or queue job"] --> B2["Validation, HTTP fetch, LLM, TTS and FFmpeg — shared env, API keys and ad-hoc retries"]
    end

    subgraph After["This demo with TPF"]
        direction LR
        A1["PHP entry point"] --> A2["tpf dev runtime and built-in llm.query"]
        A2 --> A3["PHP function host — pure product and script rules, no API keys"]
        A2 --> A4["PHP connector host — images, GD, voiceover and FFmpeg"]
    end
```

In software architecture, this split has a formal name: **Functional Core, Imperative Shell (FCIS)**. The name sounds grander than the practice. It simply means keeping your business rules in small, predictable functions (the core) and pushing network calls, storage, credentials and process wiring to the outer layer (the shell). TPF runs the pipeline shell around your PHP code so you do not have to hand-build it for every new workflow.

## What TPF gives you right out of the box

### 1. One readable blueprint, typed PHP everywhere

Open [pipeline.tpl](../pipeline.tpl) and you can see the entire seven-stage flow in one screen: every stage name, every connector timeout, the built-in `llm.query` contract (including `carryFields`, which keeps trusted product fields out of the model’s schema so an LLM cannot tamper with `jobId` or `affiliateUrl`) and every data structure passed between stages.

Running `bin/build` in `php/` invokes `tpf generate --lang php -p ../pipeline.tpl` and produces (the Node and Python editions get the same three things for their language):

- `generated/types.php`: strongly typed PHP 8.3 readonly DTOs (`VideoRequest`, `ProductDetails`, `ScriptedProduct`, `VideoResult` and friends), so your IDE catches field typos before a job ever runs.
- `generated/host.php`: the signed loopback HTTP host that dispatches incoming calls to your PHP classes.
- `generated/META-INF/pipeline/`: the compiled contract and replay topology that `tpf dev` validates at startup.

You never hand-write serialisation boilerplate or keep two separate schema definitions in sync.

### 2. Real secret isolation, not just good intentions

When [Runtime.php](../php/src/Support/Runtime.php) starts the application, it keeps credentials strictly compartmentalised across three boundaries:

- **Inside `tpf dev` only**: `OPENAI_API_KEY` or `ANTHROPIC_API_KEY` is resolved by TPF’s Tier-1 `llm.query` connector and never leaves the engine process. Neither PHP host can read it.
- **PHP function host**: receives only its loopback port and per-runtime signing secret. It runs pure product and script validation with zero provider keys and zero media environment variables.
- **PHP connector host**: handles local media work (images, GD, ElevenLabs, FFmpeg), receiving only the scoped `elevenlabs-api-key` from TPF when voiceover is enabled.

Even if someone adds a careless `var_dump($_ENV)` inside product validation — or even inside a media connector — your LLM API keys are simply not in that process.

### 3. Protection against accidental double runs

When [Generation.php](../php/src/Support/Generation.php) submits a job to `tpf dev`, it sends the job ID as the `executionKey`. If the same key is submitted again, TPF returns the existing execution result instead of running the six stages a second time. You can see this proven directly in [tools/verify-connectors.py](../tools/verify-connectors.py), which posts the same job twice and asserts that none of the stages are dispatched again.

That matters as soon as a stage calls a paid API such as ElevenLabs or OpenAI, or triggers a heavy FFmpeg render.

### 4. Clear observability without bolting on an APM stack

Every completed or failed run leaves two complementary records:

- **Native replay JSON** (`replay/*.json`): written directly by TPF, recording the pipeline topology, every stage’s `start`, `emit` and `success` (or failure) events and the exact sequence of transitions.
- **Stage telemetry** (`telemetry.jsonl`): written by the PHP handlers, recording which adapter ran (`ollama`, `mock`, `elevenlabs`, `silent-wav`, `ffmpeg`), cache hits and any fallback warnings.

When a video falls back to a storyboard or an external provider times out, you do not have to guess which step broke by grepping interleaved worker logs.

### 5. Fast offline verification with zero API spend

Because every external boundary is explicit, `php bin/console demo:verify` points TPF’s Tier-1 `llm.query` connector at a tiny deterministic loopback mock (`bin/mock-llm-server`) and swaps in silent WAV audio while still running the real `tpf dev` runtime, the real Tier-1 `llm.query` wire path, the real signed HTTP protocol, real GD slide rendering and real FFmpeg composition (when installed). You can change product rules or layout code on a flight with no Wi-Fi and still verify the full pipeline before pushing.

### 6. Freedom to change language without a rewrite

The PHP edition runs all six of its stages in PHP 8.3, because PHP handles HTTP, GD artwork, templating and orchestrating FFmpeg very cleanly. The same repository also contains Node, Python and Spring Boot editions, and all four run the **same** [pipeline.tpl](../pipeline.tpl): TPF talks to each language’s host over one typed contract, so the stages, payloads and boundaries do not change when the language does. See [Four editions, one pipeline](editions.md) for how they line up file by file.

## Skipping the EKS tax

If you have had to keep an application running on Amazon EKS, you already know how much engineering time goes into things that never show up for customers: Kubernetes minor-version upgrades, node group sizing, IAM role plumbing, Ingress controllers, Helm chart drift, pod eviction tuning and wiring up queues and dead-letter topics just so a multi-step job survives restarts.

TPF approaches deployment from the other direction. Because [pipeline.tpl](../pipeline.tpl) describes *what* the workflow does separately from *where* it runs, your PHP stages do not import AWS SDKs, queue clients or cluster-specific hooks.

```mermaid
flowchart TD
    Code["Your PHP stages and pipeline.tpl"]
    Code --> Local["Laptop via tpf dev — single binary, local state, instant replay"]
    Code --> Container["Container host via Docker or Render — zero JVM, one container, one /health port"]
    Code --> Cloud["Scaled cloud or serverless later — containers or functions without rewriting PHP stages"]
```

In this demo, production packaging is one self-contained [php/Dockerfile](../php/Dockerfile) (PHP 8.3 + FFmpeg + the native `tpf` binary — no Java runtime at all) and a 12-line [render.yaml](../render.yaml). There is no EKS cluster to patch, no sidecar mesh to debug and no queue cluster to provision just to get a reliable multi-step media service online.

And when a workflow genuinely outgrows a single container, you are not trapped: the same typed pipeline contract can target distributed container deployments or serverless runtimes without rewriting your PHP business logic or dragging Kubernetes into every developer’s laptop.

## Where to go next

- Read [Architecture](architecture.md) to trace one job through all six stages and see which PHP files own each part.
- Read [Product API](product-api.md) to see the HTTP endpoints, validation rules and response shapes.
- Read [Operating the demo](operations.md) to configure Ollama, OpenAI, ElevenLabs, Docker, Render and the verification scripts.
