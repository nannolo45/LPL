# LightPhotoLibrary server image (runs on the NAS)
# Build:  docker build -t lightphotolibrary .
# Works on x86-64 and ARM64 NAS models.

# the web app is plain JS/CSS, so build it once on the build machine's own CPU
FROM --platform=$BUILDPLATFORM node:20-alpine AS web
WORKDIR /web
COPY web/package.json web/package-lock.json* ./
RUN npm install --no-audit --no-fund
COPY web/ ./
# which build this is (set by the GitHub Actions workflow; "dev" when built by hand)
ARG GIT_SHA=dev
ARG BUILD_DATE=
ENV GIT_SHA=$GIT_SHA BUILD_DATE=$BUILD_DATE
RUN npm run build

# darktable's engine for the NAS worker (docs/nas-worker.md): the relocatable Linux engine of darktable-android
# (release files engine-linux-<arch>.tar.gz, built by its workflow p10f-linux-engine), checked by SHA-256. A platform
# without a pinned file gets no engine: the NAS worker is then simply off there.
FROM --platform=$BUILDPLATFORM alpine:3.20 AS engine
ARG TARGETARCH
ARG ENGINE_REPO=nannolo45/darktable-android
# darktable-android PR #63, CI run 47689312484 (darktable 04477d32, ONNX Runtime 1.24.3)
ARG ENGINE_TAG=engine-linux-04477d32-e55a4114e5c1
ARG ENGINE_SHA256_AMD64=76d88de3e6bb26f0f9dbcc26c00a0dbc8f3a4bc45bacf0c12199d03e3bb836c9
ARG ENGINE_SHA256_ARM64=6b0456421e95ac7b867e2ae6c44fe39b168d3033b27be3eb0349c805e0ae6340
RUN set -e; mkdir -p /opt/dtb-engine; \
    case "$TARGETARCH" in amd64) A=x86_64; S="$ENGINE_SHA256_AMD64" ;; arm64) A=aarch64; S="$ENGINE_SHA256_ARM64" ;; *) A=; S= ;; esac; \
    if [ -n "$ENGINE_TAG" ] && [ -n "$A" ] && [ -n "$S" ]; then \
      wget -q -O /tmp/e.tgz "https://github.com/$ENGINE_REPO/releases/download/$ENGINE_TAG/engine-linux-$A.tar.gz"; \
      echo "$S  /tmp/e.tgz" | sha256sum -c -; \
      tar -xzf /tmp/e.tgz -C /tmp; cp -a /tmp/engine-linux-$A/. /opt/dtb-engine/; rm -rf /tmp/e.tgz /tmp/engine-linux-$A; \
    else echo "no darktable engine for $TARGETARCH: the NAS worker is off in this image"; fi

FROM python:3.12-slim
ARG GIT_SHA=dev
ARG BUILD_DATE=
ENV LPL_GIT_SHA=$GIT_SHA LPL_BUILD_DATE=$BUILD_DATE
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    PHOTO_ROOT=/photos DATA_DIR=/data WEB_DIR=/app/web_dist PORT=8080 LPL_ENGINE_DIR=/opt/dtb-engine
# tzdata: the time zones, so TZ in docker-compose.yml works (slim images may come without them)
RUN apt-get update \
 && apt-get install -y --no-install-recommends libimage-exiftool-perl tini tzdata \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY server/requirements.txt ./
# rawpy gives fast previews from RAW files; if no wheel exists for this CPU, exiftool is used instead
# 4 Dec 2026: pinned. An unpinned rebuild pulled a FastAPI release whose telemetry crashed every request
# (opentelemetry-api 1.46 vs fastapi telemetry: TypeError in get_logger): versions that the server tests pass with
RUN pip install --no-cache-dir fastapi==0.165.1 starlette==1.7.0 uvicorn==0.54.0 pillow==13.0.0 lxml==6.1.3 numpy==2.5.3 segno==1.6.6 opentelemetry-api==1.45.0 \
 && (pip install --no-cache-dir rawpy || echo "rawpy unavailable on this platform, using exiftool for previews")
COPY server/lpl ./lpl
# the build, also in a file: a NAS app that recreates the container from a new image may keep the old container's
# environment (LPL_GIT_SHA from the first build), so the server reads this file first
RUN printf '{"sha": "%s", "date": "%s"}\n' "$GIT_SHA" "$BUILD_DATE" > /app/VERSION.json
COPY --from=web /web/dist ./web_dist
COPY --from=engine /opt/dtb-engine /opt/dtb-engine
VOLUME ["/data"]
EXPOSE 8080
HEALTHCHECK --interval=60s --timeout=5s CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8080/api/auth')" || exit 1
ENTRYPOINT ["/usr/bin/tini", "--"]
CMD ["python", "-m", "lpl.main"]
