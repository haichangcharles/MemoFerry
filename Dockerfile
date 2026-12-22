FROM python:3.12-slim AS build
WORKDIR /src
COPY pyproject.toml LICENSE PYPI.md README.md MANIFEST.in CHANGELOG.md ./
COPY src/ src/
RUN python -m pip wheel --no-cache-dir --wheel-dir /wheels ".[server]"

FROM python:3.12-slim
ARG APP_UID=10001
RUN test "$APP_UID" -gt 0 && useradd --uid "$APP_UID" --create-home opencma && install -d -o opencma -m 0700 /data
COPY --from=build /wheels /wheels
RUN python -m pip install --no-index --find-links=/wheels "memoferry[server]" && rm -rf /wheels
ENV OPENCMA_DB=/data/memory.sqlite3 OPENCMA_HOST=0.0.0.0 OPENCMA_PORT=8765 OPENCMA_ACCESS_FILE=/run/secrets/grants PYTHONDONTWRITEBYTECODE=1
USER opencma
EXPOSE 8765
HEALTHCHECK --interval=20s --timeout=5s --start-period=10s CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8765/health',timeout=3)"]
CMD ["cma-serve"]
