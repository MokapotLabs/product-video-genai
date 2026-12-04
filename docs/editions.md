# Three editions, one pipeline

[Back to the README](../README.md)

This repository contains the same product video generator in PHP, Node (TypeScript) and Python. They are not three loosely similar demos: all three compile and run the same [pipeline.yaml](../pipeline.yaml), so TPF sees one application with one contract, whichever language does the work.

## Why one shared pipeline file matters

The pipeline file describes *what* happens — seven stages in a fixed order, the typed payload passed between each pair, which stages are plain functions and which talk to the outside world, the timeouts, and the prompt for the built-in LLM step. The editions describe only *how* their stages do their part.

Keeping that description in one place means that the editions cannot quietly drift apart. If a payload gains a field, or a stage changes its timeout, there is exactly one file to edit; each edition then regenerates its types and the compiler points at any code that no longer fits.

```mermaid
flowchart TD
    Y["pipeline.yaml"] --> C["Contract fingerprint sha256:312b…"]
    C --> P["PHP: Tpf\ProductVideo classes and host.php"]
    C --> N["Node: types.ts and host.ts"]
    C --> PY["Python: types.py dataclasses and host.py"]
    P --> R["tpf dev runs the same seven stages"]
    N --> R
    PY --> R
```

[tools/check-shared-contract.py](../tools/check-shared-contract.py) checks this on every run. It confirms that the repository tracks only the root `pipeline.yaml`, compiles it for all three languages, and fails unless the contract and step manifest are identical (only the manifest’s language name differs). It also flags any edition whose `generated/` folder is older than the current pipeline.

```sh
python3 tools/check-shared-contract.py
```

At run time, each edition writes a driver-resolved copy of `pipeline.yaml` into the job or runtime folder, filling in the LLM protocol, endpoint and model from `.env`. That copy is derived from the shared file on every start; nobody edits it.

## Finding the same code in each language

The three editions follow the same layout, so a change in one is easy to mirror in the others.

| Responsibility | PHP (`php/`) | Node (`node/`) | Python (`python/`) |
| --- | --- | --- | --- |
| Validate product JSON (stage 1) | `src/Pipeline/IngestAndValidateProductStep.php` | `src/pipeline/ingest-and-validate-product.ts` | `product_video/pipeline/ingest_and_validate_product.py` |
| Check the model’s script (stage 5) | `src/Pipeline/ValidateShortScriptStep.php` | `src/pipeline/validate-short-script.ts` | `product_video/pipeline/validate_short_script.py` |
| Fetch product images (stage 2) | `src/Connector/ProductImageQuery.php` | `src/connector/product-image-query.ts` | `product_video/connector/product_image_query.py` |
| Draw slide artwork (stage 3) | `src/Video/SlideArtwork.php` (GD) | `src/video/slide-artwork.ts` (Skia canvas) | `product_video/video/slide_artwork.py` (Pillow) |
| Voiceover and narration timing (stage 6) | `src/Connector/SynthesizeVoiceoverCommand.php` | `src/connector/synthesize-voiceover.ts` | `product_video/connector/synthesize_voiceover.py` |
| Compose the MP4 (stage 7) | `src/Connector/ComposeVideoCommand.php` | `src/connector/compose-video.ts` | `product_video/connector/compose_video.py` |
| Bind stages to the generated host | `src/Pipeline/VideoHandlers.php`, `src/Connector/VideoConnectors.php` | `src/pipeline/handlers.ts`, `src/connector/video-connectors.ts` | `product_video/pipeline/handlers.py`, `product_video/connector/video_connectors.py` |
| Start the hosts and `tpf dev` | `src/Support/Runtime.php` | `src/support/runtime.ts` | `product_video/support/runtime.py` |
| Web UI and API | `public/index.php` | `src/support/web.ts` | `product_video/support/web.py` |
| Fast unit checks | `tools/verify-narration.php` | `tools/verify-narration.ts` | `tools/verify_narration.py` |

Stage 4, **Generate Short Script**, has no row: it runs inside TPF through the built-in `llm.query` connector, so no edition contains LLM code.

## What stays identical across editions

The editions differ in idiom (classes in PHP, functions in TypeScript, dataclasses in Python) but agree on everything a caller or operator can observe:

- the HTTP routes, status codes and JSON response shape described in [Product API](product-api.md);
- the validation rules and rejection messages for product JSON;
- telemetry stage names (`IngestAndValidateProductStep`, `PrepareProductArtworkCommand` and so on), so dashboards and `demo:verify` work unchanged;
- for the same input, byte-identical `render.sh`, `captions.srt` and `storyboard.json`;
- the native replay, which comes from TPF itself and names the seven authored stages from `pipeline.yaml`.

Two things are allowed to differ. Slide pixels come from different graphics libraries, so anti-aliasing varies slightly, while the layout is the same. The telemetry `adapter` value names the library that drew the slides (`gd-studio`, `canvas-studio` or `pillow-studio`).

## Adding another edition

Because the contract lives in the shared file, a new language edition is mostly a matter of filling in handlers. Assuming `tpf generate` supports the language:

```mermaid
flowchart LR
    A["Run tpf generate for the new language"] --> B["Implement the two pure functions"]
    B --> C["Implement the four media connectors"]
    C --> D["Start hosts and tpf dev from ../pipeline.yaml"]
    D --> E["Port demo:verify and run check-shared-contract.py"]
```

Keep reading `pipeline.yaml`, `fixtures/` and `web/demo.html` from the repository root rather than copying them, and make the new `demo:verify` assert the same stage names, timeline and replay as the existing three.
