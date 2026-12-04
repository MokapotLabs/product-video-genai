# syntax=docker/dockerfile:1
FROM debian:trixie-slim AS tpf-cli
ARG TPF_CLI_VERSION=latest
ARG TARGETARCH
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl jq unzip
RUN set -eu; \
    case "$TARGETARCH" in \
        amd64) platform=linux-x86_64 ;; \
        arm64) platform=linux-aarch_64 ;; \
        *) echo "Unsupported TPF architecture: $TARGETARCH" >&2; exit 1 ;; \
    esac; \
    case "$TPF_CLI_VERSION" in \
        latest|v*) tag="$TPF_CLI_VERSION" ;; \
        *) tag="v$TPF_CLI_VERSION" ;; \
    esac; \
    cd /tmp; \
    curl -fsSL --retry 3 "https://api.github.com/repos/The-Pipeline-Framework/pipelineframework-cli/releases/tags/$tag" -o release.json; \
    archive="$(jq -er --arg suffix "-$platform.zip" \
        '[.assets[].name | select(startswith("tpf-") and endswith($suffix))] | select(length == 1) | .[0]' release.json)"; \
    release="https://github.com/The-Pipeline-Framework/pipelineframework-cli/releases/download/$tag"; \
    name="${archive%.zip}"; \
    curl -fsSL --retry 3 "$release/$archive" -o "$archive"; \
    curl -fsSL --retry 3 "$release/$name.json" -o asset.json; \
    sha="$(jq -er --arg platform "$platform" 'select(.platform == $platform) | .sha256 | select(test("^[a-f0-9]{64}$"))' asset.json)"; \
    printf '%s  %s\n' "$sha" "$archive" | sha256sum -c -; \
    unzip -q "$archive"; \
    install -m 0755 "$name/bin/tpf" /usr/local/bin/tpf

# Build from the repository root so the shared pipeline.yaml, fixtures and web UI are in context:
#   docker build -f python/Dockerfile -t product-video-genai-python .
FROM python:3.13-slim-trixie
RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg fonts-dejavu-core tini \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --system --uid 10001 --home-dir /app app
COPY --from=tpf-cli /usr/local/bin/tpf /usr/local/bin/tpf
ENV PORT=8080 PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY pipeline.yaml ./
COPY fixtures fixtures
COPY web web
WORKDIR /app/python
COPY python/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
RUN tpf generate --lang py -p ../pipeline.yaml -o generated
COPY python/bin bin
COPY python/product_video product_video
COPY python/tools tools
RUN python tools/verify_narration.py \
    && mkdir -p output storage/cache/tts \
    && chown -R app:app output storage
USER app
EXPOSE 8080
ENTRYPOINT ["/usr/bin/tini","-g","--"]
CMD ["sh","-c","exec python bin/console serve 0.0.0.0:${PORT}"]
