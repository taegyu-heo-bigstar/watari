FROM python:3.12-slim
WORKDIR /app

ARG PROJECT_VERSION=0.0.1
ARG VCS_REVISION=
ARG VCS_DIRTY=unknown
LABEL org.opencontainers.image.version="${PROJECT_VERSION}" \
      org.opencontainers.image.revision="${VCS_REVISION}" \
      org.opencontainers.image.source="https://github.com/taegyu-heo-bigstar/watari" \
      io.github.taegyu-heo-bigstar.watari.schema_version="1" \
      io.github.taegyu-heo-bigstar.watari.project="watari" \
      io.github.taegyu-heo-bigstar.watari.image_component="watari-runtime" \
      io.github.taegyu-heo-bigstar.watari.contracts='{"watari.runtime-http":"1"}' \
      io.github.taegyu-heo-bigstar.watari.dirty="${VCS_DIRTY}"

COPY pyproject.toml .
COPY watari_common watari_common
COPY VERSION ./
COPY scripts/version_build.py scripts/version_build.py
RUN python3 scripts/version_build.py watari-core "$PROJECT_VERSION" "$VCS_REVISION" "$VCS_DIRTY" watari_common/_build_version.json
COPY core core
COPY light light
COPY mikami mikami
COPY matsuda matsuda
COPY ryuzaki ryuzaki
COPY runtime_controller runtime_controller
RUN pip install --no-cache-dir .
ENV PYTHONUNBUFFERED=1
CMD ["uvicorn","core.main:app","--host","0.0.0.0","--port","8000","--workers","1"]
