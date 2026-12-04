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

# Build from the repository root with a release that supports pipeline.tpl.
FROM maven:3.9-eclipse-temurin-25 AS build
COPY --from=tpf-cli /usr/local/bin/tpf /usr/local/bin/tpf
WORKDIR /app
COPY pipeline.tpl ./
COPY fixtures fixtures
COPY spring spring
WORKDIR /app/spring
RUN bin/build -B --no-transfer-progress

FROM eclipse-temurin:25-jre
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates curl ffmpeg fontconfig fonts-dejavu-core tini \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --system videoapp \
    && useradd --system --gid videoapp --home-dir /app/spring videoapp
WORKDIR /app
COPY --from=tpf-cli /usr/local/bin/tpf /usr/local/bin/tpf
COPY pipeline.tpl ./
COPY fixtures fixtures
COPY web web
COPY spring/bin/console spring/bin/console
COPY --from=build /app/spring/target/product-video-spring.jar /app/spring/target/product-video-spring.jar
WORKDIR /app/spring
RUN mkdir -p output storage/cache/tts && chown -R videoapp:videoapp output storage
USER videoapp
ENV PORT=8080
EXPOSE 8080
ENTRYPOINT ["/usr/bin/tini", "-g", "--"]
CMD ["sh", "-c", "exec bin/console serve 0.0.0.0:${PORT}"]
