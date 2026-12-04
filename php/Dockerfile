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

FROM composer:2 AS composer
FROM php:8.3-cli-trixie
RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg fonts-dejavu-core tini unzip \
        libfreetype6-dev libjpeg62-turbo-dev libpng-dev libwebp-dev libcurl4-openssl-dev \
    && docker-php-ext-configure gd --with-freetype --with-jpeg --with-webp \
    && docker-php-ext-install -j2 gd pcntl \
    && if ! php -m | grep -qi '^curl$'; then docker-php-ext-install curl; fi \
    && rm -rf /var/lib/apt/lists/*
COPY --from=tpf-cli /usr/local/bin/tpf /usr/local/bin/tpf
COPY --from=composer /usr/bin/composer /usr/bin/composer
ENV PORT=8080 PHP_CLI_SERVER_WORKERS=2
# Build from the repository root so the shared pipeline.yaml, fixtures and web UI are in context:
#   docker build -f php/Dockerfile -t product-video-genai-php .
WORKDIR /app
COPY pipeline.yaml ./
COPY fixtures fixtures
COPY web web
WORKDIR /app/php
COPY php/composer.json ./
RUN tpf generate --lang php -p ../pipeline.yaml -o generated
COPY php/bin bin
COPY php/public public
COPY php/src src
COPY php/tools/verify-narration.php tools/verify-narration.php
RUN composer install --no-interaction --no-dev --optimize-autoloader \
    && php tools/verify-narration.php \
    && mkdir -p output storage/cache/tts \
    && touch storage/cache/tts/.keep \
    && chown -R www-data:www-data output storage
USER www-data
EXPOSE 8080
ENTRYPOINT ["/usr/bin/tini","-g","--"]
CMD ["sh","-c","exec php bin/console serve 0.0.0.0:${PORT}"]
