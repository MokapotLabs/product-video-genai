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
#   docker build -f node/Dockerfile -t product-video-genai-node .
FROM node:24-trixie-slim
RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg fonts-dejavu-core tini \
    && rm -rf /var/lib/apt/lists/*
COPY --from=tpf-cli /usr/local/bin/tpf /usr/local/bin/tpf
ENV PORT=8080 NODE_ENV=production
WORKDIR /app
COPY pipeline.yaml ./
COPY fixtures fixtures
COPY web web
WORKDIR /app/node
COPY node/package.json node/package-lock.json ./
RUN npm ci --omit=dev --no-audit --no-fund
RUN tpf generate --lang ts -p ../pipeline.yaml -o generated
COPY node/bin bin
COPY node/src src
COPY node/tools tools
RUN node tools/verify-narration.ts \
    && mkdir -p output storage/cache/tts \
    && chown -R node:node output storage
USER node
EXPOSE 8080
ENTRYPOINT ["/usr/bin/tini","-g","--"]
CMD ["sh","-c","exec node bin/console.ts serve 0.0.0.0:${PORT}"]
