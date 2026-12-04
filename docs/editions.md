# Four editions, one pipeline

[Back to the README](../README.md)

The PHP, Node (TypeScript), Python and Spring Boot editions run the same [pipeline.tpl](../pipeline.tpl). Each supplies the application code behind the same typed contract.

## Why one shared pipeline file matters

The pipeline file describes *what* happens — seven stages in a fixed order, the typed payload passed between each pair, which stages are plain functions and which talk to the outside world, the timeouts, and the prompt for the built-in LLM step. The editions describe only *how* their stages do their part.

Keeping that description in one place means that the editions cannot quietly drift apart. If a payload gains a field, or a stage changes its timeout, there is exactly one file to edit; regenerate the PHP, Node and Python types, then build Spring Boot to check its Java records against the new contract.

```mermaid
flowchart TD
    Y["pipeline.tpl"] --> C["Contract fingerprint sha256:312b…"]
    C --> P["PHP: Tpf\ProductVideo classes and host.php"]
    C --> N["Node: types.ts and host.ts"]
    C --> PY["Python: types.py dataclasses and host.py"]
    C --> J["Spring Boot: checked Java records and annotated services"]
    P --> R["tpf dev runs the same seven stages"]
    N --> R
    PY --> R
    J --> R
```

[tools/check-shared-contract.py](../tools/check-shared-contract.py) checks this on every run. It confirms that the checkout contains only the root `pipeline.tpl` as its pipeline source, compiles it for all three languages, and fails unless the contract and step manifest are identical (only the manifest’s language name differs). It flags stale generated hosts and a stale Spring contract under `spring/target/contract/` when those outputs exist. `spring/bin/build` checks the Java records against that contract.

```sh
python3 tools/check-shared-contract.py
```

At run time, each edition writes a driver-resolved copy of `pipeline.tpl` into the job or runtime folder, filling in the LLM protocol, endpoint and model from `.env`. That copy is derived from the shared file on every start; nobody edits it.

## Finding the same code in each language

The four editions follow the same layout, so a change in one is easy to mirror in the others.

| Responsibility | PHP (`php/`) | Node (`node/`) | Python (`python/`) | Spring Boot (`spring/`) |
| --- | --- | --- | --- | --- |
| Validate product JSON (stage 1) | `src/Pipeline/IngestAndValidateProductStep.php` | `src/pipeline/ingest-and-validate-product.ts` | `product_video/pipeline/ingest_and_validate_product.py` | [ProductFunctions.java](../spring/src/main/java/demo/video/ProductFunctions.java) |
| Check the model’s script (stage 5) | `src/Pipeline/ValidateShortScriptStep.php` | `src/pipeline/validate-short-script.ts` | `product_video/pipeline/validate_short_script.py` | [ProductFunctions.java](../spring/src/main/java/demo/video/ProductFunctions.java) |
| Fetch product images (stage 2) | `src/Connector/ProductImageQuery.php` | `src/connector/product-image-query.ts` | `product_video/connector/product_image_query.py` | [Artwork.java](../spring/src/main/java/demo/video/Artwork.java) |
| Draw slide artwork (stage 3) | `src/Video/SlideArtwork.php` (GD) | `src/video/slide-artwork.ts` (Skia canvas) | `product_video/video/slide_artwork.py` (Pillow) | [Artwork.java (Java2D)](../spring/src/main/java/demo/video/Artwork.java) |
| Voiceover and narration timing (stage 6) | `src/Connector/SynthesizeVoiceoverCommand.php` | `src/connector/synthesize-voiceover.ts` | `product_video/connector/synthesize_voiceover.py` | [Narration.java](../spring/src/main/java/demo/video/Narration.java) |
| Compose the MP4 (stage 7) | `src/Connector/ComposeVideoCommand.php` | `src/connector/compose-video.ts` | `product_video/connector/compose_video.py` | [Composition.java](../spring/src/main/java/demo/video/Composition.java) |
| Bind stages to TPF | `src/Pipeline/VideoHandlers.php`, `src/Connector/VideoConnectors.php` | `src/pipeline/handlers.ts`, `src/connector/video-connectors.ts` | `product_video/pipeline/handlers.py`, `product_video/connector/video_connectors.py` | [ProductFunctions.java](../spring/src/main/java/demo/video/ProductFunctions.java), [MediaConnectors.java](../spring/src/main/java/demo/video/MediaConnectors.java) |
| Start the hosts and `tpf dev` | `src/Support/Runtime.php` | `src/support/runtime.ts` | `product_video/support/runtime.py` | [LocalPipeline.java](../spring/src/main/java/demo/video/LocalPipeline.java) |
| Web UI and API | `public/index.php` | `src/support/web.ts` | `product_video/support/web.py` | [WebApi.java](../spring/src/main/java/demo/video/WebApi.java) |
| Fast unit checks | `tools/verify-narration.php` | `tools/verify-narration.ts` | `tools/verify_narration.py` | [ProductVideoTest.java](../spring/src/test/java/demo/video/ProductVideoTest.java) |

Stage 4, **Generate Short Script**, has no row: it runs inside TPF through the built-in `llm.query` connector, so no edition contains LLM code.

## What stays identical across editions

The four editions share these behaviours:

- the HTTP routes, status codes and JSON response shape described in [Product API](product-api.md);
- the validation rules and rejection messages for product JSON;
- telemetry stage names (`IngestAndValidateProductStep`, `PrepareProductArtworkCommand` and so on), so dashboards and `demo:verify` work unchanged;
- for the same input, matching caption timing and storyboard fields for the same script and audio;
- the native replay, which comes from TPF itself and names the seven authored stages from `pipeline.tpl`.

Rasterisation and text metrics vary with the graphics library. The telemetry `adapter` value names the library that drew the slides (`gd-studio`, `canvas-studio`, `pillow-studio` or `java2d-studio`).

## Adding another edition

Because the contract lives in the shared file, a new language edition is mostly a matter of filling in handlers. Assuming `tpf generate` supports the language:

```mermaid
flowchart LR
    A["Run tpf generate for the new language"] --> B["Implement the two pure functions"]
    B --> C["Implement the four media connectors"]
    C --> D["Start hosts and tpf dev from ../pipeline.tpl"]
    D --> E["Port demo:verify and run check-shared-contract.py"]
```

Keep reading `pipeline.tpl`, `fixtures/` and `web/demo.html` from the repository root rather than copying them, and make the new `demo:verify` assert the same stage names, timeline and replay as the existing editions.
