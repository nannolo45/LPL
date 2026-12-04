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

FROM python:3.12-slim
ARG GIT_SHA=dev
ARG BUILD_DATE=
ENV LPL_GIT_SHA=$GIT_SHA LPL_BUILD_DATE=$BUILD_DATE
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    PHOTO_ROOT=/photos DATA_DIR=/data WEB_DIR=/app/web_dist PORT=8080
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
VOLUME ["/data"]
EXPOSE 8080
HEALTHCHECK --interval=60s --timeout=5s CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8080/api/auth')" || exit 1
ENTRYPOINT ["/usr/bin/tini", "--"]
CMD ["python", "-m", "lpl.main"]
